import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from alembic import command
from alembic.config import Config
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient

from comic_api import database as db
from comic_api import system_settings as settings
from comic_api import task_queue as queue
from comic_pipeline import settings as config
from comic_pipeline.models import Project


class SystemSettingsTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.old_env = dict(os.environ)
        self.attrs = {
            name: getattr(config, name, None)
            for name in [
                *settings.FIELDS,
                *settings.SECRETS,
                "TEXT_API_HOST",
                "TEXT_MODEL_DISPLAY",
                "PROJECT_DIR",
                "LAST_PROJECT_FILE",
            ]
        }
        os.environ["DATABASE_URL"] = "sqlite:///" + str(Path(self.temp.name) / "db.sqlite")
        db._engine = db._sessions = None
        command.upgrade(Config("alembic.ini"), "head")
        config.PROJECT_DIR = Path(self.temp.name) / "projects"
        config.LAST_PROJECT_FILE = Path(self.temp.name) / "last.txt"
        queue.ITEMS.clear()

    def tearDown(self):
        db.engine().dispose()
        db._engine = db._sessions = None
        queue.ITEMS.clear()
        os.environ.clear()
        os.environ.update(self.old_env)
        for name, value in self.attrs.items():
            if value is not None:
                setattr(config, name, value)
            elif hasattr(config, name):
                delattr(config, name)
        from comic_api.service_status import CACHE

        CACHE.clear()
        self.temp.cleanup()

    def test_default_creation_is_a_snapshot(self):
        from comic_api import server

        settings.save_generation({"shot": {"preset": "draft"}, "character": {"preset": "high"}})
        with patch.object(server, "STATE", server.State()):
            result = server.api_new_project({"title": "使用默认尺寸"})
        project = Project.load(config.PROJECT_DIR / (result["id"] + ".json"))
        self.assertEqual(project.settings["generation_resolution"]["shot"]["preset"], "draft")
        settings.save_generation({"shot": {"preset": "standard"}})
        self.assertEqual(settings.generation()["character"]["preset"], "high")
        self.assertEqual(
            Project.load(config.PROJECT_DIR / (project.id + ".json")).settings[
                "generation_resolution"
            ]["shot"]["preset"],
            "draft",
        )

    def test_project_can_override_defaults_and_edit_later(self):
        from comic_api import server

        with patch.object(server, "STATE", server.State()):
            result = server.api_new_project(
                {
                    "title": "自定义",
                    "generation_resolution": {
                        "shot": {"preset": "custom", "width": 640, "height": 960},
                        "character": {"preset": "default"},
                    },
                }
            )
            value = server.get_project_settings(result["id"])
            self.assertEqual(value["generation_resolution"]["shot"]["width"], 640)
            server.set_project_settings(
                result["id"],
                {"title": "已修改", "generation_resolution": {"shot": {"preset": "high"}}},
            )
            self.assertEqual(server.get_project_settings(result["id"])["title"], "已修改")

    def test_model_changes_are_stored_applied_and_write_only(self):
        from comic_pipeline.qwenedit import QwenEditClient
        from comic_pipeline.textclient import TextClient

        payload = {
            "TEXT_API_BASE": "http://127.0.0.1:31000/v1",
            "TEXT_MODEL": "qwen-test",
            "TEXT_TIMEOUT": 700,
            "COMFY_API_HOST": "http://127.0.0.1:8189",
            "QWEN_IMAGE_MODEL": "test.gguf",
            "TEXT_API_KEY": "test-private-text-key",
            "COMFY_API_KEY": "test-private-image-key",
        }
        result = settings.save_models(payload)
        self.assertNotIn("test-private", json.dumps(result))
        self.assertEqual(TextClient().base_url, payload["TEXT_API_BASE"])
        self.assertEqual(TextClient().model, "qwen-test")
        image = QwenEditClient()
        self.assertEqual(image.host, payload["COMFY_API_HOST"])
        self.assertEqual(image.session.headers["Authorization"], "Bearer test-private-image-key")
        config.TEXT_MODEL = "temporary"
        os.environ["QWEN_IMAGE_MODEL"] = "temporary"
        settings.apply()
        self.assertEqual(config.TEXT_MODEL, "qwen-test")
        graph = image._prepare_graph({"1": {"class_type": "UNETLoader", "inputs": {}}})
        self.assertEqual(graph["1"]["inputs"]["unet_name"], "test.gguf")
        settings.save_models({"TEXT_API_KEY": ""})
        self.assertEqual(db.get(settings.KEY)["models"]["TEXT_API_KEY"], "test-private-text-key")

    def test_config_change_refused_during_work(self):
        queue.enqueue("/api/novel/index", {}, "book")
        with self.assertRaises(HTTPException) as caught:
            settings.save_models({"TEXT_MODEL": "other"})
        self.assertEqual(caught.exception.status_code, 409)
        self.assertIsNone(db.get(settings.KEY))

    def test_invalid_fields_and_sizes(self):
        for payload in (
            {"TEXT_TIMEOUT": True},
            {"TEXT_API_BASE": "file:///etc/passwd"},
            {"TEXT_API_BASE": "http://secret:pass@localhost/v1"},
            {"IMAGE_FAMILY": "unknown"},
            {"OTHER": "x"},
        ):
            with self.assertRaises(ValueError):
                settings.save_models(payload)
        with self.assertRaises(ValueError):
            settings.resolve_project({"shot": []})

    def test_public_api_does_not_return_saved_keys(self):
        settings.save_models({"TEXT_API_KEY": "private-key"})
        app = FastAPI()
        settings.install(app, Mock())
        with TestClient(app) as client:
            result = client.get("/api/system/settings")
            self.assertEqual(result.status_code, 200)
            self.assertNotIn("private-key", result.text)

    def test_sidebar_probes_show_model_names_and_are_cached(self):
        from comic_api import service_status

        def request(url, **kwargs):
            response = Mock()
            response.ok = True
            response.json.return_value = (
                {"data": [{"id": config.TEXT_MODEL}]} if url.endswith("models") else {}
            )
            return response

        service_status.CACHE.clear()
        with patch.object(service_status.requests, "get", side_effect=request) as get:
            result = service_status.probe(True)
            self.assertTrue(result["text"]["ok"])
            self.assertEqual(result["text"]["name"], config.TEXT_MODEL)
            self.assertTrue(result["image"]["name"])
            service_status.probe()
            self.assertEqual(get.call_count, 2)

    def test_sidebar_reports_configured_model_not_ready(self):
        from comic_api import service_status

        def request(url, **kwargs):
            response = Mock()
            response.ok = True
            response.json.return_value = {"data": [{"id": "different-model"}]}
            return response

        service_status.CACHE.clear()
        with patch.object(service_status.requests, "get", side_effect=request):
            value = service_status.probe(True)
        self.assertFalse(value["text"]["ok"])
        self.assertEqual(value["text"]["message"], "模型未就绪")

    def test_startup_seeds_model_metadata_and_restores_database_precedence(self):
        with patch.object(config, "DATA_DIR", Path(self.temp.name)):
            settings.initialize()
            initial = db.get(settings.KEY)
            self.assertEqual(initial["models"]["TEXT_MODEL"], config.TEXT_MODEL)
            self.assertNotIn("TEXT_API_KEY", initial["models"])
            settings.save_models({"TEXT_MODEL": "persisted-qwen"})
            config.TEXT_MODEL = "environment-placeholder"
            settings.initialize()
            self.assertEqual(config.TEXT_MODEL, "persisted-qwen")

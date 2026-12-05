"""Platform contracts: migrations, auth, durable queue and state isolation."""

import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from alembic import command
from alembic.config import Config
from fastapi import FastAPI
from fastapi.testclient import TestClient

from comic_api import auth, library
from comic_api import database as db
from comic_api import task_queue as q
from comic_pipeline import settings
from comic_pipeline.models import Character, Project, Shot


class PlatformTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.old_project_dir = settings.PROJECT_DIR
        settings.PROJECT_DIR = Path(self.temp.name) / "projects"
        self.old_url = os.environ.get("DATABASE_URL")
        os.environ["DATABASE_URL"] = "sqlite:///" + str(Path(self.temp.name) / "test.db")
        db._engine = db._sessions = None
        command.upgrade(Config("alembic.ini"), "head")
        q.ITEMS.clear()

    def tearDown(self):
        db.engine().dispose()
        db._engine = db._sessions = None
        q.ITEMS.clear()
        if self.old_url is None:
            os.environ.pop("DATABASE_URL", None)
        else:
            os.environ["DATABASE_URL"] = self.old_url
        settings.PROJECT_DIR = self.old_project_dir
        self.temp.cleanup()

    def test_migration_roundtrip_and_document(self):
        db.save("test", {"中文": ["状态"]})
        self.assertEqual(db.get("test"), {"中文": ["状态"]})
        command.downgrade(Config("alembic.ini"), "base")
        command.upgrade(Config("alembic.ini"), "head")
        self.assertIsNone(db.get("test"))

    def test_queue_persists_and_cancelled_queue_does_not_cancel_running_batch(self):
        first = q.enqueue("/test", {"text": "作品"}, "project")
        second = q.enqueue("/test", {}, "project")
        state = Mock()
        self.assertEqual(q.payload(q.ITEMS[second])["queue_position"], 2)
        q.cancel(second, state)
        state.batch.cancel.assert_not_called()
        self.assertEqual(db.tasks()[1]["state"], "cancelled")
        self.assertEqual(db.tasks()[0]["payload"]["text"], "作品")
        token = q.CURRENT.set(first)
        try:
            q.register("test", "测试任务")
            q.update(first, "一步", 0.5)
            q.run(first, lambda: {"done": True})
        finally:
            q.CURRENT.reset(token)
        self.assertEqual(db.tasks()[0]["state"], "done")

    def test_auth_and_revocation(self):
        with db.session() as s:
            s.add(db.User(name="admin", password=auth.HASHER.hash("long-password-123")))
        app = FastAPI()
        auth.install(app, lambda: False, set())

        @app.get("/api/private")
        def private():
            return {"ok": True}

        with TestClient(app) as client:
            self.assertEqual(client.get("/api/private").status_code, 401)
            self.assertEqual(
                client.post(
                    "/api/auth/login", json={"username": "admin", "password": "bad"}
                ).status_code,
                401,
            )
            login = client.post(
                "/api/auth/login", json={"username": "admin", "password": "long-password-123"}
            )
            self.assertEqual(login.status_code, 200)
            self.assertIn("httponly", login.headers["set-cookie"].lower())
            self.assertEqual(client.get("/api/private").status_code, 200)
            self.assertEqual(
                client.post(
                    "/api/auth/logout", headers={"origin": "https://evil.invalid"}
                ).status_code,
                403,
            )
            client.post("/api/auth/logout")
            self.assertEqual(client.get("/api/private").status_code, 401)

    def test_state_generation_does_not_mutate_identity_assets(self):
        character = Character(name="林晚", design="黑发，白色外套", main_visual="original.png")
        project = Project(characters=[character], shots=[Shot(characters=[character.name])])
        pipe = Mock()

        state = Mock()
        state.get_project.return_value = project
        state.pipeline.return_value = pipe
        app = FastAPI()
        library.install(
            app, state, lambda *a: "task", lambda jid, fn: fn(), lambda *a: None, lambda *a: None
        )
        with (
            patch("comic_pipeline.state_assets.generate", return_value=("new-state.png", "revision")),
            patch("comic_pipeline.scene_planning.compile_scene", return_value={}),
            patch("comic_pipeline.scene_consistency.review_scene"),
            TestClient(app) as client,
        ):
            asset = client.post(
                "/api/character/state",
                json={"character_id": character.id, "name": "雨夜", "description": "深色雨衣"},
            ).json()
            result = client.post(
                "/api/character/state/generate",
                json={"character_id": character.id, "state_id": asset["id"]},
            )
            self.assertEqual(result.status_code, 200)
            bound = client.post(
                "/api/shot/state",
                json={
                    "shot_id": project.shots[0].id,
                    "character_id": character.id,
                    "state_id": asset["id"],
                },
            )
            self.assertEqual(bound.status_code, 200)
            self.assertEqual(project.shots[0].look_override[character.name], "state:" + asset["id"])
        self.assertEqual(character.main_visual, "original.png")
        stored = db.get("library:" + project.id)["characters"][character.id]["states"][0]
        self.assertEqual(stored["image"], "new-state.png")
        self.assertEqual(len(stored["versions"]), 1)

    def test_duplicate_submission_reuses_active_task(self):
        one = q.enqueue("/test", {"id": "a"}, "project")
        self.assertEqual(one, q.enqueue("/test", {"id": "a"}, "project"))
        self.assertNotEqual(one, q.enqueue("/test", {"id": "b"}, "project"))

    def test_job_pagination_and_soft_delete(self):
        app = FastAPI()
        q.install(app, Mock())
        ids = [q.enqueue("/test", {"n": n}, "project") for n in range(25)]
        q.finish(ids[0], {"message": "done"})
        with TestClient(app) as client:
            data = client.get("/api/jobs?page=2&page_size=10").json()
            self.assertEqual(len(data["jobs"]), 10)
            self.assertEqual(data["total"], 25)
            self.assertEqual(client.post("/api/jobs/" + ids[1] + "/delete").status_code, 409)
            self.assertEqual(client.post("/api/jobs/" + ids[0] + "/delete").status_code, 200)
            self.assertEqual(client.get("/api/jobs").json()["total"], 24)
        with db.session() as session:
            self.assertIsNotNone(session.get(db.Task, ids[0]).deleted_at)
        self.assertEqual(len(db.tasks()), 24)

    def test_resource_and_book_exclusion(self):
        text = {"id": "text", "path": "/api/novel/index", "project_id": "a", "group_id": "book-a"}
        image = {
            "id": "image",
            "path": "/api/service/load-image-model",
            "project_id": "b",
            "group_id": "book-b",
        }
        self.assertEqual(q.waiting_reason(image, [text]), "")
        same_book = {**image, "group_id": "book-a"}
        self.assertIn("数据依赖", q.waiting_reason(same_book, [text]))
        second_text = {**text, "id": "other", "group_id": "book-b"}
        self.assertIn("文字模型", q.waiting_reason(second_text, [text]))

    def test_two_resource_tasks_run_together_with_isolated_projects(self):
        import threading

        from comic_api.server import State

        a, b = Project(title="A"), Project(title="B")
        a.save()
        b.save()
        state = State(project=a)
        barrier = threading.Barrier(2)
        original = dict(q.HANDLERS)

        def handle(payload):
            project = state.get_project()
            barrier.wait(timeout=5)
            self.assertEqual(project.id, payload["project_id"])
            project.summary = payload["value"]
            project.save()
            return {"id": project.id}

        q.HANDLERS["/test/text"] = handle
        q.HANDLERS["/api/service/load-image-model"] = handle
        first = q.enqueue("/test/text", {"project_id": a.id, "value": "alpha"}, a.id)
        second = q.enqueue(
            "/api/service/load-image-model", {"project_id": b.id, "value": "beta"}, b.id
        )
        try:
            q.start(state)
            deadline = time.time() + 8
            while time.time() < deadline and any(
                q.ITEMS[j]["state"] in ("queued", "running") for j in (first, second)
            ):
                time.sleep(0.05)
            self.assertEqual(q.ITEMS[first]["state"], "done", q.ITEMS[first])
            self.assertEqual(q.ITEMS[second]["state"], "done", q.ITEMS[second])
            self.assertEqual(Project.load(settings.PROJECT_DIR / (a.id + ".json")).summary, "alpha")
            self.assertEqual(Project.load(settings.PROJECT_DIR / (b.id + ".json")).summary, "beta")
        finally:
            q.stop()
            for thread in list(q.RUNNING.values()):
                thread.join(timeout=5)
            q.HANDLERS.clear()
            q.HANDLERS.update(original)
            q.THREAD = q.LEASE = None
            q.STOP.clear()

    def test_character_asset_checkpoint_skips_isolated_state_clone(self):
        from unittest.mock import patch

        from comic_pipeline.pipeline import Pipeline

        c = Character(name="林青")
        p = Project(characters=[c])
        with patch.object(p, "save") as save:
            Pipeline.publish_character_asset(p, c)
            save.assert_called_once()
            Pipeline.publish_character_asset(p, Character.from_dict(c.to_dict()))
            save.assert_called_once()

    def test_archived_records_retain_original_content(self):
        from sqlalchemy import select

        stamp = db.archive("character", "role-id", {"name": "林青", "image": "kept.png"})
        with db.session() as session:
            row = session.scalar(select(db.DeletedRecord))
            self.assertEqual(row.deleted_at, stamp)
            self.assertEqual(row.body["record"]["image"], "kept.png")

    def test_project_soft_delete_preserves_files_and_is_hidden(self):
        import json
        from unittest.mock import patch

        from comic_api import server

        p = Project(title="Soft-delete fixture", novel_text="原文保留")
        path = p.save()
        with (
            patch.object(server, "STATE", server.State(project=p)),
            patch.object(settings, "LAST_PROJECT_FILE", Path(self.temp.name) / "last.txt"),
        ):
            response = server.delete_project({"id": p.id})
            self.assertTrue(response["deleted_at"])
            self.assertNotIn(p.id, [row["id"] for row in server.api_project_list()["projects"]])
        self.assertTrue(path.exists())
        self.assertEqual(json.loads(path.read_text(encoding="utf-8"))["novel_text"], "原文保留")
        with self.assertRaisesRegex(ValueError, "已删除"):
            Project.load(path)
        with db.session() as session:
            self.assertIsNotNone(session.get(db.Document, "project:" + p.id).deleted_at)

    def test_style_reference_upload_and_soft_delete(self):
        import io
        from unittest.mock import patch

        from PIL import Image

        from comic_api import server
        from comic_pipeline import style_registry

        app = FastAPI()
        app.add_api_route("/upload", server.upload_style_reference, methods=["POST"])
        with patch.object(settings, "DATA_DIR", Path(self.temp.name)):
            data = style_registry.save(
                {
                    "style": {
                        "name": "上传参考的测试画风",
                        "prompt": "3D立体材质",
                        "group": "测试",
                        "enabled": True,
                    }
                }
            )
            sid = next(row["id"] for row in data["styles"] if row["name"] == "上传参考的测试画风")
            buffer = io.BytesIO()
            Image.new("RGB", (48, 64), "purple").save(buffer, format="PNG")
            with TestClient(app) as client:
                response = client.post(
                    "/upload",
                    data={"id": sid},
                    files={"file": ("style.png", buffer.getvalue(), "image/png")},
                )
                self.assertEqual(response.status_code, 200, response.text)
            row = next(row for row in style_registry.read()["styles"] if row["id"] == sid)
            image = Path(row["reference_image"])
            self.assertTrue(image.is_file())
            data = style_registry.save({"delete": sid})
            self.assertTrue(next(row for row in data["styles"] if row["id"] == sid)["deleted_at"])
            self.assertTrue(image.is_file())
            self.assertNotIn(sid, settings.STYLE_PRESETS)

    def test_preview_and_model_loading_use_correct_resource_lanes(self):
        paths = q.install(FastAPI(), Mock())
        for path in (
            "/api/studio/rewrite-preview",
            "/api/service/load-text-model",
            "/api/service/load-image-model",
        ):
            self.assertIn(path, paths)
        self.assertEqual(q.resources_for("/api/studio/rewrite-preview"), ["text"])
        self.assertEqual(q.resources_for("/api/service/load-image-model"), ["image"])

    def test_restart_retains_queue_and_marks_interrupted_work(self):
        from unittest.mock import patch

        first = q.enqueue("/test", {}, "project")
        second = q.enqueue("/test", {"variant": 2}, "project")
        q.ITEMS[first].update(state="running", started=time.time())
        q.persist(q.ITEMS[first])
        q.ITEMS.clear()
        with patch.object(q.threading, "Thread"):
            q.start(Mock())
        try:
            self.assertEqual(q.ITEMS[first]["state"], "failed")
            self.assertIn("重启", q.ITEMS[first]["error"])
            self.assertEqual(q.ITEMS[second]["state"], "queued")
        finally:
            q.LEASE.close()
            q.THREAD = q.LEASE = None

    def test_long_index_resume_keeps_identity_and_reuses_checkpoints(self):
        from types import SimpleNamespace
        from unittest.mock import patch

        from comic_pipeline import long_novel

        class Client:
            model = "fake-index"
            base_url = "http://test.invalid"
            calls = 0
            fail = True

            def chat_json(self, messages, **kwargs):
                self.calls += 1
                if self.fail and self.calls == 3:
                    raise ConnectionError("network interruption")
                return {
                    "characters": [
                        {
                            "name": "赵青",
                            "states": [
                                {
                                    "name": "灰色外套",
                                    "description": "穿着灰色外套",
                                    "chapter": "第一章",
                                    "evidence": "赵青穿着灰色外套",
                                }
                            ],
                        }
                    ],
                    "events": [],
                    "continuity_summary": "赵青穿着灰色外套继续赶路",
                }

        client = Client()
        project = Project(novel_text=("赵青穿着灰色外套，拿着旧信向车站走去。" * 300))
        pipe = SimpleNamespace(text=client, _check_stop=lambda: False)
        state = SimpleNamespace(get_project=lambda: project, pipeline=lambda: pipe)
        app = FastAPI()
        library.install(
            app,
            state,
            lambda *args: "task",
            lambda jid, fn: fn(),
            lambda *args: None,
            lambda *args: None,
        )
        with (
            patch.object(settings, "LONG_NOVEL_CHUNK_SIZE", 1200),
            patch.object(settings, "LONG_NOVEL_OVERLAP", 100),
        ):
            with TestClient(app) as api:
                with self.assertRaises(ConnectionError):
                    api.post("/api/novel/index", json={})
                self.assertEqual(len(project.characters), 1)
                character_id = project.characters[0].id
                client.fail = False
                before = client.calls
                response = api.post("/api/novel/index", json={})
                self.assertEqual(response.status_code, 200)
                saved = db.get("library:" + project.id)
                self.assertEqual(saved["coverage"], 1)
                self.assertEqual(len(project.characters), 1)
                self.assertEqual(project.characters[0].id, character_id)
                manifest = long_novel.progress_for(project)[0]
                self.assertGreaterEqual(manifest["cache_hits"], 2)
                self.assertEqual(client.calls - before, manifest["completed_chunks"] - 2)

    def test_task_list_does_not_repeat_full_novel_in_every_poll(self):
        jid = q.enqueue("/test", {}, "project")
        q.ITEMS[jid]["result"] = {
            "novel_text": "甲" * 402182,
            "downloads": [{"kind": "pdf", "url": "/api/download?path=test"}],
        }
        detail = q.payload(q.ITEMS[jid])
        summary = q.payload(q.ITEMS[jid], include_result=False)
        self.assertIn("novel_text", detail["result"])
        self.assertNotIn("novel_text", summary["result"])
        self.assertEqual(len(summary["result"]["downloads"]), 1)

    def test_chapter_migration_and_active_source_revision(self):
        from sqlalchemy import select

        from comic_pipeline import chapters

        book = Project(novel_text="第一章 起点\n原文甲。\n第二章 终点\n原文乙。")
        chapters.prepare(book)
        with db.session() as session:
            rows = list(
                session.scalars(select(db.ChapterRecord).where(db.ChapterRecord.book_id == book.id))
            )
            self.assertEqual(len(rows), 2)
        book.novel_text += "\n第三章 新篇\n原文丙。"
        chapters.prepare(book)
        with db.session() as session:
            active = list(
                session.scalars(
                    select(db.ChapterRecord).where(
                        db.ChapterRecord.book_id == book.id, db.ChapterRecord.active.is_(True)
                    )
                )
            )
            self.assertEqual(len(active), 3)
            self.assertTrue(all(row.source_hash == book.source_hash for row in active))

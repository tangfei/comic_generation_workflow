import copy
import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from alembic import command
from alembic.config import Config
from fastapi import FastAPI
from fastapi.testclient import TestClient
from PIL import Image
from sqlalchemy import inspect

from comic_api import database as db
from comic_api import lora_api, lora_store, task_queue
from comic_pipeline import outpaint, settings
from comic_pipeline.imageclient import ImageClient
from comic_pipeline.loras import inject
from comic_pipeline.models import Character, Project


class LoRAOutpaintContracts(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.old_url = os.environ.get("DATABASE_URL")
        os.environ["DATABASE_URL"] = "sqlite:///" + str(self.root / "database.sqlite")
        db._engine = db._sessions = None
        command.upgrade(Config("alembic.ini"), "head")
        self.patches = [
            patch.object(settings, "DATA_DIR", self.root / "data"),
            patch.object(settings, "OUTPUT_ROOT", self.root / "outputs"),
            patch.object(settings, "PROJECT_DIR", self.root / "data" / "projects"),
            patch.object(
                lora_store,
                "installed",
                return_value=[
                    "style-a.safetensors",
                    "style-b.safetensors",
                    "outpaint-v2.safetensors",
                    "minimax_h3.safetensors",
                ],
            ),
        ]
        for item in self.patches:
            item.start()
        self.source = self.root / "data" / "source.png"
        self.source.parent.mkdir(parents=True)
        Image.new("RGB", (96, 128), (20, 40, 60)).save(self.source)

    def tearDown(self):
        for item in reversed(self.patches):
            item.stop()
        db.engine().dispose()
        db._engine = db._sessions = None
        if self.old_url is None:
            os.environ.pop("DATABASE_URL", None)
        else:
            os.environ["DATABASE_URL"] = self.old_url
        self.tmp.cleanup()

    def record(self, filename="style-a.safetensors", purpose="generation"):
        return lora_store.save(
            {
                "name": filename,
                "filename": filename,
                "purpose": purpose,
                "family": "qwen_image_2.1",
                "enabled": True,
            }
        )

    def test_migration_crud_and_soft_delete_preserve_file_registration(self):
        self.assertIn("loras", inspect(db.engine()).get_table_names())
        row = self.record()
        lora_store.save_profiles(
            {"generation": [{"id": row["id"], "strength": 0.65}], "outpaint": []}
        )
        self.assertEqual(lora_store.resolve()[0]["strength"], 0.65)
        self.assertTrue(lora_store.delete(row["id"]))
        self.assertEqual(lora_store.records(), [])
        self.assertEqual(lora_store.profiles()["generation"], [])
        restored = self.record()
        self.assertEqual(restored["id"], row["id"])

    def test_purpose_and_architecture_isolation(self):
        row = self.record("outpaint-v2.safetensors", "outpaint")
        with self.assertRaisesRegex(ValueError, "扩图LoRA"):
            lora_store.resolve("generation", [{"id": row["id"], "strength": 1}])
        with self.assertRaisesRegex(ValueError, "至少选择"):
            lora_store.resolve("outpaint", [])
        with self.assertRaisesRegex(ValueError, "H3"):
            self.record("minimax_h3.safetensors")

    def test_disabled_default_is_skipped_and_explicit_choice_rejected(self):
        row = self.record()
        lora_store.save_profiles({"generation": [{"id": row["id"], "strength": 1}]})
        lora_store.save({**row, "enabled": False})
        self.assertEqual(lora_store.resolve(), [])
        with self.assertRaises(ValueError):
            lora_store.resolve("generation", [{"id": row["id"], "strength": 1}])

    def test_duplicate_nan_and_filename_escape_rejected(self):
        row = self.record()
        for weight in (float("nan"), float("inf"), 3):
            with self.assertRaises(ValueError):
                lora_store.resolve("generation", [{"id": row["id"], "strength": weight}])
        with self.assertRaises(ValueError):
            lora_store.resolve("generation", [{"id": row["id"]}, {"id": row["id"]}])
        for value in ("../secret.safetensors", "/etc/model.safetensors", "C:/model.safetensors"):
            with self.assertRaises(ValueError):
                lora_store.filename(value)

    def test_ordered_multi_lora_graph_is_acyclic_and_does_not_mutate_source(self):
        graph = {
            "1": {"class_type": "UnetLoaderGGUF", "inputs": {"unet_name": "qwen.gguf"}},
            "2": {"class_type": "TextEncodeQwenImage21", "inputs": {"clip": ["clip", 0]}},
            "3": {"class_type": "KSampler", "inputs": {"model": ["1", 0]}},
            "4": {"class_type": "QwenImage21UnionApply", "inputs": {"model": ["1", 0]}},
        }
        source = copy.deepcopy(graph)
        result = inject(
            graph,
            [
                {"filename": "style-a.safetensors", "strength": 0.5},
                {"filename": "style-b.safetensors", "strength": 0.8},
            ],
        )
        self.assertEqual(graph, source)
        self.assertEqual(result["comic_lora_0"]["inputs"]["model"], ["1", 0])
        self.assertEqual(result["comic_lora_1"]["inputs"]["model"], ["comic_lora_0", 0])
        self.assertEqual(result["3"]["inputs"]["model"], ["comic_lora_1", 0])
        self.assertEqual(result["4"]["inputs"]["model"], ["comic_lora_1", 0])
        self.assertEqual(
            inject(result, [{"filename": "style-a.safetensors", "strength": 1}]), result
        )

    def test_default_stack_does_not_affect_non_qwen_workflow(self):
        row = self.record()
        lora_store.save_profiles({"generation": [{"id": row["id"], "strength": 1}]})
        graph = {"1": {"class_type": "UNETLoader", "inputs": {"unet_name": "z-image.safetensors"}}}
        self.assertIs(inject(graph), graph)

    def test_image_cache_changes_with_active_stack_and_strength(self):
        client = ImageClient.__new__(ImageClient)
        template = SimpleNamespace(sampler_inputs={}, name="test", source="test", models={})
        before = client._cache_key("test", [], (512, 512), 42, template)
        row = self.record()
        lora_store.save_profiles({"generation": [{"id": row["id"], "strength": 0.5}]})
        after = client._cache_key("test", [], (512, 512), 42, template)
        lora_store.save_profiles({"generation": [{"id": row["id"], "strength": 0.8}]})
        stronger = client._cache_key("test", [], (512, 512), 42, template)
        self.assertEqual(len({before, after, stronger}), 3)

    def test_outpaint_canvas_rounding_and_exact_original_pixels(self):
        info = outpaint.source_info(self.source)
        pad, size = outpaint.margins(info, {"left": 33})
        self.assertEqual(size[0] % 32, 0)
        self.assertEqual(size[1] % 32, 0)
        original = Image.open(self.source).convert("RGB")
        merged = outpaint.stitch(Image.new("RGB", size, "white"), original, pad)
        crop = merged.crop(
            (pad["left"], pad["top"], pad["left"] + original.width, pad["top"] + original.height)
        )
        self.assertEqual(crop.tobytes(), original.tobytes())
        with self.assertRaises(ValueError):
            outpaint.source_info(self.root / "outside.png")
        with self.assertRaises(ValueError):
            outpaint.margins(info, {"left": -1})
        with self.assertRaises(ValueError):
            outpaint.margins(info, {"left": 0})

    def test_outpaint_uses_dedicated_loras_and_never_changes_source(self):
        before = self.source.read_bytes()
        spec = [{"filename": "outpaint-v2.safetensors", "strength": 1, "purpose": "outpaint"}]
        with patch("comic_pipeline.qwenedit.QwenEditClient") as client:
            client.return_value.generate.return_value = Image.new("RGB", (160, 128), "gray")
            result = outpaint.run(
                {"source_path": str(self.source), "left": 32, "right": 32, "seed": 42},
                "project",
                spec,
            )
            client.assert_called_once_with(loras=spec, lora_purpose="outpaint")
            self.assertTrue(client.return_value.generate.call_args.kwargs["preserve_canvas"])
            self.assertEqual(client.return_value.generate.call_args.kwargs["steps"], 25)
        self.assertEqual(self.source.read_bytes(), before)
        self.assertTrue(Path(result["image_path"]).is_file())

    def test_adoption_updates_generated_assets_but_not_uploaded_sources(self):
        output = self.root / "data" / "expanded.png"
        Image.new("RGB", (160, 128), "white").save(output)
        person = Character(
            name="林青",
            main_visual=str(self.source),
            face_source=str(self.source),
            pose_source=str(self.source),
        )
        project = Project(characters=[person])
        project.save()
        value = {
            "outpaint_id": "test-result",
            "project_id": project.id,
            "source_path": str(self.source),
            "source_version": outpaint.source_info(self.source)["source_version"],
            "image_path": str(output),
            "applied": False,
        }
        db.save("outpaint:test-result", value)
        state = Mock()
        state.get_project.return_value = project
        app = FastAPI()
        lora_api.install(app, state, lambda *a: "job", lambda jid, fn: fn(), Mock(), Mock())
        response = TestClient(app).post("/api/outpaint/apply", json={"outpaint_id": "test-result"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(person.main_visual, str(output))
        self.assertEqual(person.face_source, str(self.source))
        self.assertEqual(person.pose_source, str(self.source))
        self.assertTrue(self.source.exists())
        self.assertTrue(db.get("outpaint:test-result")["applied"])
        self.assertEqual(task_queue.resources_for("/api/outpaint/start"), ["image"])
        self.assertEqual(task_queue.resources_for("/api/outpaint/apply"), ["io"])

    def test_studio_adoption_keeps_original_and_reference(self):
        import json

        from comic_pipeline import studio

        folder = settings.OUTPUT_ROOT / "创作工坊" / "qa-creation"
        folder.mkdir(parents=True)
        original = folder / "image.png"
        Image.new("RGB", (96, 128), "blue").save(original)
        output = self.root / "data" / "studio-expanded.png"
        Image.new("RGB", (160, 128), "white").save(output)
        meta = {"image": str(original), "reference_image": str(self.source)}
        (folder / "meta.json").write_text(json.dumps(meta), encoding="utf-8")
        project = Project()
        project.save()
        db.save(
            "outpaint:studio-result",
            {
                "outpaint_id": "studio-result",
                "project_id": project.id,
                "source_path": str(original),
                "source_version": outpaint.source_info(original)["source_version"],
                "image_path": str(output),
                "applied": False,
            },
        )
        state = Mock()
        state.get_project.return_value = project
        app = FastAPI()
        lora_api.install(app, state, lambda *a: "job", lambda jid, fn: fn(), Mock(), Mock())
        response = TestClient(app).post(
            "/api/outpaint/apply", json={"outpaint_id": "studio-result"}
        )
        self.assertEqual(response.status_code, 200)
        creation = studio.history(None)[0]
        self.assertEqual(creation["image"], str(output))
        self.assertEqual(creation["original_image"], str(original))
        self.assertEqual(creation["reference_image"], str(self.source))
        self.assertEqual(json.loads((folder / "meta.json").read_text()), meta)

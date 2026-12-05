import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi import FastAPI
from fastapi.testclient import TestClient

from comic_api import task_queue
from comic_pipeline import imggen, settings, workflow_state
from comic_pipeline.models import Character, Project, Shot


class WorkflowRecoveryTests(unittest.TestCase):
    def test_partial_retry_preserves_checkpoint_and_task_identity(self):
        item = {
            "id": "job",
            "state": "running",
            "path": "/api/character/states/generate-all",
            "cancel_requested": False,
            "started": 1,
        }
        application = FastAPI()
        task_queue.install(application, None)
        with (
            patch.dict(task_queue.ITEMS, {"job": item}, clear=True),
            patch.object(task_queue, "persist"),
        ):
            token = task_queue.CURRENT.set("job")
            try:
                task_queue.save_checkpoint("character_states", {"completed": ["a"]})
                task_queue.finish(
                    "job",
                    {
                        "batch_counts": {"completed": 1, "failed": 1},
                        "failed_items": [{"id": "b"}],
                        "message": "部分完成",
                    },
                )
                self.assertEqual(item["state"], "partial")
                response = TestClient(application).post("/api/jobs/job/retry")
                self.assertEqual(response.status_code, 202)
                self.assertEqual(response.json()["job_id"], "job")
                self.assertEqual(item["state"], "queued")
                self.assertEqual(task_queue.checkpoint("character_states"), {"completed": ["a"]})
            finally:
                task_queue.CURRENT.reset(token)

    def test_legacy_clean_run_retry_will_not_repeat_reset(self):
        item = {
            "id": "job",
            "state": "failed",
            "path": "/api/auto/start",
            "started": 1,
            "payload": {"reset_generated": True},
        }
        application = FastAPI()
        task_queue.install(application, None)
        with (
            patch.dict(task_queue.ITEMS, {"job": item}, clear=True),
            patch.object(task_queue, "persist"),
        ):
            self.assertEqual(TestClient(application).post("/api/jobs/job/retry").status_code, 202)
        self.assertTrue(item["checkpoints"]["project_reset"])

    def test_pose_and_reference_changed_only_for_dependent_shot(self):
        with tempfile.TemporaryDirectory() as folder:
            scene_path = Path(folder) / "scene.png"
            ref = Path(folder) / "ref.png"
            pose = Path(folder) / "pose.png"
            for path in (scene_path, ref, pose):
                path.write_bytes(b"placeholder")
            a = Shot(index=1, characters=["A"], image_path=str(scene_path), status="已完成")
            b = Shot(index=2, characters=["B"], image_path=str(scene_path), status="已完成")
            project = Project(
                shots=[a, b],
                characters=[
                    Character(name="A", main_visual=str(ref)),
                    Character(name="B"),
                ],
            )
            for shot in (a, b):
                shot.image_revision = workflow_state.shot_revision(project, shot)
            self.assertEqual(workflow_state.export_blockers(project), [])
            ref.write_bytes(b"replacement reference")
            self.assertEqual(workflow_state.shot_status(project, a), "待重新生成")
            self.assertEqual(workflow_state.shot_status(project, b), "已完成")
            a.image_revision = workflow_state.shot_revision(project, a)
            a.pose_image = str(pose)
            self.assertEqual(workflow_state.shot_status(project, a), "待重新生成")
            self.assertIn("第 1 镜", workflow_state.export_blockers(project)[0])
            self.assertTrue(scene_path.exists())

    def test_shot_batch_retries_pending_without_rerendering_success(self):
        with (
            tempfile.TemporaryDirectory() as folder,
            patch.object(settings, "INTER_SHOT_DELAY", 0),
            patch.object(settings, "SKIP_ON_ERROR", True),
            patch.object(Project, "save", autospec=True) as save,
        ):
            first, second = Shot(index=1), Shot(index=2)
            project = Project(shots=[first, second])
            batch = imggen.ShotBatchGenerator(
                type("Pipe", (), {"ensure_pages": lambda self, p: None})()
            )
            tried = []

            def generate(project, shot, **options):
                tried.append(shot.index)
                if shot.index == 2 and tried.count(2) == 1:
                    raise RuntimeError("temporary failure")
                path = Path(folder) / f"{shot.index}.png"
                path.write_bytes(b"image")
                shot.image_path, shot.status = str(path), "已完成"

            with patch.object(batch, "_generate_with_repair", side_effect=generate):
                batch.run(project)
                self.assertEqual([item["id"] for item in batch.failed_items], [second.id])
                self.assertEqual(save.call_count, 2)
                batch.run(project)
                self.assertEqual(batch.failed_items, [])
            self.assertEqual(tried, [1, 2, 2])

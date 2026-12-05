import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from comic_pipeline import studio


class StudioVisibility(unittest.TestCase):
    def rows(self, history, jobs, deleted=None):
        with (
            patch.object(studio, "history", return_value=history),
            patch("comic_api.database.get", return_value=deleted or {}),
            patch("comic_api.database.tasks", return_value=jobs),
            patch("comic_api.database.enabled", return_value=True),
        ):
            return studio.creation_records()

    def job(self, state="queued"):
        return {
            "id": "job-one",
            "path": "/api/studio/generate",
            "state": state,
            "created": 100,
            "payload": {"topic": "A library", "mode": "poster", "style_id": "cg"},
            "progress": 0.4,
            "message": "Working",
            "result": None,
        }

    def test_pending_creation_visible_before_any_output(self):
        row = self.rows([], [self.job()])[0]
        self.assertEqual(row["topic"], "A library")
        self.assertEqual(row["state"], "queued")
        self.assertEqual(row["image"], "")
        self.assertEqual(row["job_id"], "job-one")

    def test_failed_retry_keeps_one_row_with_same_identifier(self):
        job = self.job("failed")
        job["error"] = "Model unavailable"
        first = self.rows([], [job])[0]
        job["state"] = "queued"
        job["error"] = ""
        second = self.rows([], [job])[0]
        self.assertEqual(first["id"], second["id"])
        self.assertEqual(first["message"], "Model unavailable")

    def test_completed_asset_deduplicates_job_and_preserves_creation_time(self):
        with tempfile.TemporaryDirectory() as folder:
            image = Path(folder) / "image.png"
            image.write_bytes(b"test")
            job = self.job("done")
            job["result"] = {"meta": {"image": str(image)}}
            rows = self.rows([{"id": "asset", "image": str(image)}], [job])
            self.assertEqual(len(rows), 1)
            self.assertEqual(rows[0]["state"], "done")
            self.assertEqual(rows[0]["job_id"], "job-one")
            self.assertEqual(rows[0]["created_ts"], 100)
            self.assertEqual(self.rows([], [job], {Path(image).parent.name: 123}), [])

    def test_deleted_task_creation_and_other_task_types_are_hidden(self):
        other = self.job()
        other["path"] = "/api/studio/rewrite-preview"
        self.assertEqual(self.rows([], [self.job(), other], {"task-job-one": 123}), [])

    def test_new_job_reusing_old_deleted_image_stays_visible(self):
        with tempfile.TemporaryDirectory() as folder:
            image = Path(folder) / "old-result.png"
            image.write_bytes(b"test")
            job = self.job("done")
            job["created"] = 200
            job["result"] = {"meta": {"image": str(image), "cache_hit": True}}
            rows = self.rows([], [job], {Path(folder).name: 150})
            self.assertEqual(len(rows), 1)
            self.assertEqual(rows[0]["image"], str(image))
            self.assertEqual(rows[0]["state"], "done")

    def test_two_jobs_sharing_legacy_image_are_distinct_creations(self):
        with tempfile.TemporaryDirectory() as folder:
            image = Path(folder) / "image.png"
            image.write_bytes(b"test")
            first = self.job("done")
            first["result"] = {"meta": {"image": str(image)}}
            second = {**first, "id": "second-job", "created": 200}
            rows = self.rows([{"id": "asset", "image": str(image)}], [first, second])
            self.assertEqual(len(rows), 2)
            self.assertEqual({row["job_id"] for row in rows}, {"job-one", "second-job"})

    def test_done_job_without_file_remains_visible_as_failed(self):
        job = self.job("done")
        job["result"] = {"meta": {"image": "/missing/file.png"}}
        rows = self.rows([], [job])
        self.assertEqual(rows[0]["state"], "failed")
        self.assertIn("结果图片不可用", rows[0]["message"])

    def test_same_seed_requests_each_generate_and_save_unique_results(self):
        from PIL import Image

        with (
            tempfile.TemporaryDirectory() as folder,
            patch.object(studio.config, "OUTPUT_ROOT", Path(folder)),
            patch.object(studio.config, "IMAGE_FAMILY", "qwen"),
            patch.object(
                studio,
                "build_prompt",
                side_effect=lambda body: (
                    "A bright library",
                    "",
                    {
                        "mode": "poster",
                        "style_id": "cg",
                        "size": [64, 64],
                        "topic": "A library",
                        "overlay_text": False,
                    },
                ),
            ),
            patch("comic_pipeline.qwenedit.QwenEditClient") as client,
        ):
            client.return_value.generate_t2i.return_value = Image.new("RGB", (64, 64), "white")
            payload = {"mode": "poster", "topic": "A library", "seed": 42, "rewrite": False}
            first = studio.generate(payload)
            second = studio.generate(payload)
            self.assertEqual(client.return_value.generate_t2i.call_count, 2)
            self.assertNotEqual(first["image"], second["image"])
            self.assertTrue(Path(first["image"]).is_file())
            self.assertTrue(Path(second["image"]).is_file())
            self.assertNotIn("cache_hit", second)

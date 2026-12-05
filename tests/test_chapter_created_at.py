import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from comic_pipeline import chapters
from comic_pipeline.models import Project


class ChapterCreationTimes(unittest.TestCase):
    def test_existing_child_creation_time_is_used_not_load_time(self):
        with (
            tempfile.TemporaryDirectory() as folder,
            patch.object(chapters.config, "PROJECT_DIR", Path(folder)),
            patch("comic_api.database.enabled", return_value=False),
        ):
            book = Project(
                id="book",
                created_at="2025-01-01 01:00:00",
                chapters=[{"id": "chapter", "project_id": "child", "number": 1, "title": "第一章"}],
            )
            (Path(folder) / "child.json").write_text(
                json.dumps({"created_at": "2026-01-02 03:04:05", "shots": []}), encoding="utf-8"
            )
            first = chapters.chapter_list(book)[0]
            second = chapters.chapter_list(book)[0]
            self.assertEqual(first["created_at"], "2026-01-02 03:04:05")
            self.assertEqual(first["created_at"], second["created_at"])
            self.assertFalse(first["created_at_inferred"])

    def test_new_chapter_timestamp_survives_prepare_and_refresh(self):
        book = Project(id="book", novel_text="第一章 开始\n早晨出门。\n第二章 后续\n傍晚回家。")
        with (
            patch.object(Project, "save"),
            patch.object(chapters, "_now", return_value="2026-01-02 03:04:05"),
        ):
            rows = chapters.prepare(book)
        self.assertTrue(rows)
        self.assertTrue(all(r["created_at"] == "2026-01-02 03:04:05" for r in rows))
        with patch.object(chapters, "_now", return_value="2099-01-01 00:00:00"):
            self.assertEqual(chapters.prepare(book)[0]["created_at"], "2026-01-02 03:04:05")


if __name__ == "__main__":
    unittest.main()

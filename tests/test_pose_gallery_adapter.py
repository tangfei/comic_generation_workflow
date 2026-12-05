import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from fastapi import FastAPI
from fastapi.testclient import TestClient

from comic_api import pose_gallery
from comic_pipeline.models import Character, Project
from comic_pipeline.scene_composition import requested_support


class PoseGalleryAdapter(unittest.TestCase):
    def test_search_pagination_and_ai_selection_are_catalog_bound(self):
        rows = [
            {
                "id": "full_single_P001_front",
                "name": "坐姿读书",
                "category": "坐姿",
                "angle": "正面",
            },
            {
                "id": "full_single_P002_side",
                "name": "站立扶桌",
                "category": "站姿",
                "angle": "侧面",
            },
        ]
        with (
            tempfile.TemporaryDirectory() as folder,
            patch.object(pose_gallery, "root", return_value=Path(folder)),
        ):
            (Path(folder) / "catalog.json").write_text(json.dumps(rows), encoding="utf-8")
            state = Mock()
            state.pipeline.return_value.text.chat_json.return_value = {
                "pose_id": rows[1]["id"],
                "reason": "符合站立要求",
            }
            app = FastAPI()
            pose_gallery.install(app, state)
            client = TestClient(app)
            result = client.get("/api/pose-gallery?q=侧面&page_size=1").json()
            self.assertEqual(result["total"], 1)
            self.assertEqual(result["items"][0]["id"], rows[1]["id"])
            selected = client.post("/api/pose-gallery/recommend", json={"text": "站在桌边"}).json()
            self.assertEqual(selected["pose"]["id"], rows[1]["id"])
            state.pipeline.return_value.text.chat_json.return_value = {
                "pose_id": "invented",
                "reason": "none",
            }
            self.assertIsNone(
                client.post("/api/pose-gallery/recommend", json={"text": "站在桌边"}).json()["pose"]
            )

    def test_background_context_cannot_request_extra_people(self):
        person = Character(name="Lin")
        other = Character(name="Chen")
        project = Project(characters=[person, other], novel_text="Chen is next door")
        self.assertFalse(
            requested_support(project, person, {"description": "一个人站在厨房台面旁"})
        )
        self.assertTrue(
            requested_support(project, person, {"description": "坐在出租车后排，司机坐在前排"})
        )
        self.assertFalse(
            requested_support(
                project,
                person,
                {
                    "description": "厨房",
                    "scene_details_source": "manual",
                    "scene_details_manual": {"supporting_characters": "无"},
                },
            )
        )


if __name__ == "__main__":
    unittest.main()

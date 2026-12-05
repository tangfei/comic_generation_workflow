import copy
import unittest
from unittest.mock import Mock, patch

from fastapi import FastAPI
from fastapi.testclient import TestClient

from comic_api import library
from comic_pipeline.models import Character, Project


class StaleStateDescription(unittest.TestCase):
    def test_text_edit_discards_old_unchanged_body_fields_but_keeps_new_edits(self):
        character = Character(id="role", name="Lin")
        project = Project(characters=[character])
        old_details = {
            "location": "桌边",
            "pose": "站立",
            "hands": "双手扶桌",
            "legs": "双脚着地",
            "clothing_details": "蓝色长袖运动服",
        }
        old = {
            "id": "state",
            "name": "休息",
            "description": "站在桌边",
            "scene_details": old_details,
            "scene_details_manual": old_details,
            "image": "old.png",
        }
        data = {"characters": {"role": {"states": [old]}}}
        state = Mock()
        state.get_project.return_value = project
        app = FastAPI()
        library.install(app, state, Mock(), Mock(), Mock(), Mock())
        with (
            patch.object(library.db, "get", side_effect=lambda key: copy.deepcopy(data)),
            patch.object(library.state_store, "save_library"),
        ):
            response = TestClient(app).post(
                "/api/character/state",
                json={
                    "character_id": "role",
                    "id": "state",
                    "name": "休息",
                    "description": "穿运动服俯卧软垫，双腿并拢",
                    "scene_details": {**old_details, "gaze": "看向软垫前方"},
                },
            )
            response.raise_for_status()
            asset = response.json()
            self.assertEqual(asset["scene_details_manual"], {"gaze": "看向软垫前方"})
            self.assertNotIn("pose", asset["scene_details"])
            self.assertEqual(asset["previous_clothing"], "蓝色长袖运动服")
            self.assertEqual(asset["image"], "old.png")
            self.assertTrue(asset["needs_regeneration"])


if __name__ == "__main__":
    unittest.main()

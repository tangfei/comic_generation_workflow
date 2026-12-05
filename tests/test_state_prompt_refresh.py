import copy
import unittest
from unittest.mock import Mock, patch

from fastapi import FastAPI
from fastapi.testclient import TestClient

from comic_api import library, task_queue
from comic_pipeline import scene_planning, state_assets
from comic_pipeline.models import Character, Project


class StatePromptRefresh(unittest.TestCase):
    def setUp(self):
        self.person = Character(id="lin", name="Lin", age="30")
        self.project = Project(id="book", characters=[self.person])

    def test_saved_pose_cannot_be_hidden_by_old_summary(self):
        asset = {
            "description": "穿蓝色外套坐在椅子上",
            "scene_details_source": "manual",
            "scene_details_manual": {"location": "窗边椅子", "pose": "坐姿", "props": "手持一本书"},
            "scene_plan": {"render_summary": "站在门边", "scene_details": {}},
        }
        client = Mock(model="test")
        client.chat_json.return_value = {
            "scene_details": {"location": "门边", "pose": "站姿"},
            "render_summary": "站在门边",
        }
        plan = scene_planning.compile_scene(self.project, self.person, asset, client)
        prompt = state_assets.state_prompt(self.project, self.person, asset)
        self.assertIn("坐姿", prompt)
        self.assertIn("手持一本书", prompt)
        self.assertNotIn("站在门边", prompt)
        self.assertIn("坐姿", plan["render_summary"])
        # An unchanged saved revision still reuses the valid planning cache.
        scene_planning.compile_scene(self.project, self.person, asset, client)
        self.assertEqual(client.chat_json.call_count, 1)

    def test_deferred_generation_reads_latest_save_and_records_input(self):
        old = {"id": "state", "name": "reading", "description": "站在门边", "edited_at": 1}
        stored = {"characters": {"lin": {"states": [old]}}}
        callbacks = []
        state = Mock()
        state.get_project.return_value = self.project
        app = FastAPI()
        results = []

        def write(key, value):
            stored.clear()
            stored.update(copy.deepcopy(value))

        def plan(project, character, asset, client):
            asset["scene_plan"] = {
                "scene_details": asset.get("scene_details", {}),
                "render_summary": asset["description"],
            }

        def render(project, character, asset):
            self.assertEqual(asset["description"], "坐在窗边读书")
            return "new-image.png", "new-revision"

        with (
            patch.object(library.db, "get", side_effect=lambda key: copy.deepcopy(stored)),
            patch.object(library.db, "save", side_effect=write),
            patch.object(scene_planning, "compile_scene", side_effect=plan),
            patch("comic_pipeline.scene_consistency.review_scene"),
            patch.object(state_assets, "generate", side_effect=render),
            patch.object(Project, "save"),
        ):
            library.install(
                app, state, lambda *a: "job", lambda jid, fn: callbacks.append(fn), Mock(), Mock()
            )
            client = TestClient(app)
            client.post(
                "/api/character/state/generate", json={"character_id": "lin", "state_id": "state"}
            ).raise_for_status()
            saved = client.post(
                "/api/character/state",
                json={
                    "character_id": "lin",
                    "id": "state",
                    "name": "reading",
                    "description": "坐在窗边读书",
                    "scene_details": {"location": "窗边", "pose": "坐姿"},
                },
            )
            saved.raise_for_status()
            results.append(callbacks.pop()())
            latest = stored["characters"]["lin"]["states"][0]
            self.assertEqual(latest["image"], "new-image.png")
            self.assertEqual(latest["versions"][-1]["edited_at"], saved.json()["edited_at"])
            self.assertEqual(latest["versions"][-1]["scene_details"]["pose"], "坐姿")
            self.assertEqual(len(latest["versions"][-1]["prompt_sha256"]), 64)

    def test_new_saved_revision_gets_followup_job(self):
        state = Mock()
        state.get_project.return_value = self.project
        app = FastAPI()
        app.post("/api/character/state/generate")(lambda payload: {})
        row = {"id": "state", "edited_at": 1}
        with (
            patch.object(
                task_queue.db,
                "get",
                side_effect=lambda key: {"characters": {"lin": {"states": [row]}}},
            ),
            patch.object(task_queue, "enqueue", return_value="job") as enqueue,
        ):
            task_queue.install(app, state)
            client = TestClient(app)
            client.post(
                "/api/character/state/generate", json={"character_id": "lin", "state_id": "state"}
            ).raise_for_status()
            first = copy.deepcopy(enqueue.call_args.args[1])
            row["edited_at"] = 2
            client.post(
                "/api/character/state/generate", json={"character_id": "lin", "state_id": "state"}
            ).raise_for_status()
            second = enqueue.call_args.args[1]
            self.assertNotEqual(first, second)
            self.assertEqual(second["state_revision"], 2)


if __name__ == "__main__":
    unittest.main()

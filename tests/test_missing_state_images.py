import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from fastapi import FastAPI
from fastapi.testclient import TestClient

from comic_api import library, state_image_batches, task_queue
from comic_pipeline.models import Character, Project


class MissingStateImages(unittest.TestCase):
    def test_only_missing_files_for_active_characters_and_states_are_selected(self):
        with tempfile.TemporaryDirectory() as folder:
            image = Path(folder) / "existing.png"
            image.write_bytes(b"existing")
            p = Project(
                characters=[Character(id="one", name="One"), Character(id="two", name="Two")]
            )
            data = {
                "characters": {
                    "one": {
                        "states": [
                            {"id": "done", "image": str(image)},
                            {"id": "empty", "image": ""},
                            {"id": "lost", "image": str(Path(folder) / "lost.png")},
                            {"id": "deleted", "deleted_at": 1},
                        ]
                    },
                    "two": {"states": [{"id": "second"}]},
                    "unrelated": {"states": [{"id": "outsider"}]},
                }
            }
            self.assertEqual(
                state_image_batches.targets(p, data),
                [("one", "empty"), ("one", "lost"), ("two", "second")],
            )
            self.assertEqual(state_image_batches.targets(p, data, "two"), [("two", "second")])
            self.assertEqual(image.read_bytes(), b"existing")

    def test_filled_state_is_skipped_on_retry(self):
        with tempfile.TemporaryDirectory() as folder:
            p = Project(characters=[Character(id="one", name="One")])
            asset = {"id": "state"}
            data = {"characters": {"one": {"states": [asset]}}}
            self.assertEqual(len(state_image_batches.targets(p, data)), 1)
            image = Path(folder) / "new.png"
            image.write_bytes(b"new")
            asset["image"] = str(image)
            self.assertEqual(state_image_batches.targets(p, data), [])

    def test_no_missing_images_finishes_without_calling_image_model(self):
        state = Mock()
        state.get_project.return_value = Project(characters=[])
        app = FastAPI()
        results = []
        with (
            patch.object(library.db, "get", return_value={"characters": {}}),
            patch("comic_pipeline.state_assets.generate") as render,
        ):
            library.install(
                app,
                state,
                lambda *args: "job",
                lambda jid, fn: results.append(fn()),
                Mock(),
                Mock(),
            )
            response = TestClient(app).post("/api/character/states/fill-missing", json={})
            self.assertEqual(response.status_code, 200)
            self.assertEqual(results[0]["state_ids"], [])
            render.assert_not_called()
        self.assertEqual(
            task_queue.resources_for("/api/character/states/fill-missing"), ["text", "image"]
        )

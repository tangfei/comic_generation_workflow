import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi import FastAPI
from fastapi.testclient import TestClient

from comic_api import asset_quarantine, project_context, task_queue
from comic_pipeline import asset_storage
from comic_pipeline.models import Character, Project


class ProjectAssetIsolation(unittest.TestCase):
    def test_same_named_role_and_same_role_id_have_different_project_folders(self):
        role = Character(id="role", name="Driver")
        a, b = (
            Project(id="project_a", characters=[role]),
            Project(id="project_b", characters=[role]),
        )
        self.assertNotEqual(
            asset_storage.character_dir(a, role), asset_storage.character_dir(b, role)
        )
        child = Project(id="chapter", book_id=a.id, characters=[role])
        self.assertEqual(
            asset_storage.character_dir(a, role), asset_storage.character_dir(child, role)
        )

    def test_uploaded_face_wins_and_foreign_project_reference_is_rejected(self):
        with (
            tempfile.TemporaryDirectory() as folder,
            patch.object(asset_storage.settings, "CHARACTER_DIR", Path(folder) / "characters"),
            patch.object(asset_storage.settings, "UPLOAD_DIR", Path(folder) / "uploads"),
        ):
            role = Character(id="role", name="Main")
            project = Project(id="project_a", characters=[role])
            source = Path(folder) / "uploads/projects/project_a/role/face.png"
            source.parent.mkdir(parents=True)
            source.write_bytes(b"own face")
            role.face_source = str(source)
            reference, provenance = asset_storage.identity_reference(project, role)
            self.assertEqual(Path(reference).read_bytes(), source.read_bytes())
            self.assertEqual(provenance["source_path"], str(source))
            source.write_bytes(b"replaced later")
            self.assertEqual(Path(reference).read_bytes(), b"own face")
            self.assertEqual(provenance["source"], "face_source")
            self.assertEqual(provenance["project_id"], project.id)
            self.assertEqual(len(provenance["sha256"]), 64)
            other = Project(id="project_b", characters=[role])
            with self.assertRaisesRegex(ValueError, "不属于"):
                asset_storage.identity_reference(other, role)

    def test_ambiguous_old_generated_refs_are_quarantined_not_uploaded_faces(self):
        a = Project(
            id="project_a",
            characters=[
                Character(id="one", name="Driver", main_visual="shared.png", face_source="own.png")
            ],
        )
        b = Project(
            id="project_b",
            characters=[Character(id="two", name="Driver", main_visual="shared.png")],
        )
        with patch.object(Project, "save"):
            changed = asset_quarantine.quarantine([a, b])
        self.assertEqual(len(changed), 2)
        self.assertEqual(a.characters[0].main_visual, "")
        self.assertEqual(a.characters[0].face_source, "own.png")
        self.assertEqual(
            a.settings["quarantined_character_assets"]["one"]["assets"]["main_visual"], "shared.png"
        )

    def test_request_project_is_independent_of_global_last_project(self):
        app = FastAPI()

        @app.get("/api/project")
        def read():
            return {"id": task_queue.SCOPE.get()["project"].id}

        project_context.install(app)
        with (
            patch("comic_api.auth.identity", return_value="admin"),
            patch.object(Project, "load", side_effect=lambda path: Project(id=Path(path).stem)),
        ):
            client = TestClient(app)
            self.assertEqual(
                client.get("/api/project", headers={"X-Project-Id": "first"}).json()["id"], "first"
            )
            self.assertEqual(
                client.get("/api/project", headers={"X-Project-Id": "second"}).json()["id"],
                "second",
            )
            self.assertEqual(
                client.get("/api/project", headers={"X-Project-Id": "first"}).json()["id"], "first"
            )
            self.assertEqual(
                client.get("/api/project", headers={"X-Project-Id": "../second"}).status_code, 400
            )
        self.assertIsNone(task_queue.SCOPE.get())


if __name__ == "__main__":
    unittest.main()

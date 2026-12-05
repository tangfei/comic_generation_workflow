"""Skipped pose generation must never erase user assets."""

import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from comic_api import server
from comic_pipeline.models import Character, Project, Shot
from comic_pipeline.pipeline import Pipeline
from comic_pipeline.qwencomic import QwenComicClient


class PoseFlowTests(unittest.TestCase):
    def test_qwen_skip_is_successful_and_preserves_every_pose(self):
        with tempfile.TemporaryDirectory() as tmp:
            image = Path(tmp) / "pose_01_shot1.png"
            image.write_bytes(b"confirmed pose")
            shot = Shot(pose_image=str(image), pose_skeleton=str(image))
            project = Project(shots=[shot])
            with (
                patch.object(server.STATE, "get_project", return_value=project),
                patch.object(
                    server.STATE, "pipeline", return_value=SimpleNamespace(storyboard_t2i=True)
                ),
                patch.object(server, "serialize_project", return_value={"id": project.id}),
            ):
                result = server.api_storyboard_poses25()
            self.assertEqual(result["status"], "skipped")
            self.assertEqual(shot.pose_image, str(image))
            self.assertEqual(shot.pose_skeleton, str(image))
            self.assertTrue(image.exists())

    def test_shot_state_changes_prompt_and_reference_without_changing_identity(self):
        with tempfile.TemporaryDirectory() as tmp:
            reference = Path(tmp) / "state.png"
            reference.write_bytes(b"image fixture")
            character = Character(
                name="林晚",
                hard_features={"outfit": "深蓝制服"},
                extra_looks={
                    "state:rain": {"main_visual": str(reference), "description": "灰色雨衣"}
                },
            )
            shot = Shot(
                characters=[character.name],
                shot_type="中景",
                description="林晚站在车站等候",
                look_override={character.name: "state:rain"},
            )
            project = Project(characters=[character], shots=[shot])
            pipe = Pipeline(text_client=Mock(), image_client=QwenComicClient())
            prompt = pipe.build_shot_prompt(project, shot, include_bubbles=False)
            self.assertIn("灰色雨衣", prompt)
            self.assertEqual(character.hard_features["outfit"], "深蓝制服")
            plan = pipe.plan_shot_refs(project, shot)
            self.assertIn(str(reference), [item["path"] for item in plan])

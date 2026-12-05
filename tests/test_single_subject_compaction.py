import unittest
from unittest.mock import Mock

from comic_pipeline.models import Character, Project
from comic_pipeline.scene_composition import composition_issues
from comic_pipeline.scene_consistency import review_scene
from comic_pipeline.state_assets import state_prompt


class SingleSubjectCompaction(unittest.TestCase):
    def test_solo_prompt_has_no_generic_companion_instructions_or_raw_fields(self):
        person = Character(name="Lin", age="30")
        project = Project(characters=[person])
        details = {
            "location": "厨房台面旁",
            "pose": "站立并微微向左转头",
            "body_support": "左手撑台面",
            "hands": "左手扶台面，右手放松",
            "camera": "侧面中景",
            "clothing_details": "长袖蓝衬衫与灰色长裤",
        }
        asset = {
            "description": "厨房整理",
            "scene_details_source": "manual",
            "scene_details_manual": details,
            "scene_plan": {"scene_details": details},
        }
        client = Mock(model="test")
        summary = (
            "Lin穿长袖蓝衬衫和灰色长裤，站在厨房台面旁，左手扶台面，头微微转向左侧，侧面中景。"
        )
        client.chat_json.return_value = {
            "consistent": True,
            "subject_count": 1,
            "render_summary": summary,
            "issues": [],
        }
        review_scene(project, person, asset, client)
        prompt = state_prompt(project, person, asset)
        self.assertIn("只有1个人", prompt)
        self.assertNotIn("配角", prompt)
        self.assertNotIn("同框人物", prompt)
        self.assertNotIn("双手位置：", prompt)
        self.assertEqual(prompt.count(summary), 1)
        self.assertNotIn("左手撑台面", prompt)

    def test_single_person_cannot_be_reviewed_as_two(self):
        issues = composition_issues(
            {"location": "厨房", "pose": "站立"},
            {"subject_count": 2, "render_summary": "两个相同的人分别站立和转头"},
        )
        self.assertTrue(any("只有1个人" in e for e in issues))

    def test_labeled_field_dump_cannot_pass_as_compact_summary(self):
        self.assertTrue(
            composition_issues(
                {"location": "厨房", "pose": "站立"},
                {
                    "subject_count": 1,
                    "render_summary": "位置：厨房；姿势：站立；双手：台面；双腿：站立",
                },
            )
        )

    def test_absent_support_markers_stay_single(self):
        self.assertEqual(
            composition_issues(
                {"location": "厨房", "pose": "站立", "supporting_characters": "无"},
                {"subject_count": 1, "render_summary": "一个穿蓝衬衫的人站在厨房台面旁。"},
            ),
            [],
        )


if __name__ == "__main__":
    unittest.main()

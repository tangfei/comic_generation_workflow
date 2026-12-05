import unittest
from unittest.mock import Mock, patch

from comic_pipeline import scene_planning, state_assets
from comic_pipeline.models import Character, Project


class SimpleScenePlans(unittest.TestCase):
    def test_optional_fields_stay_empty_and_one_pose_is_preserved(self):
        character = Character(name="Lin", age="30")
        project = Project(characters=[character])
        asset = {"name": "rest", "description": "穿灰色长袖睡衣左侧卧在床上"}
        client = Mock(model="test")
        client.chat_json.return_value = {
            "scene_details": {
                "location": "床上",
                "pose": "左侧卧",
                "hands": "",
                "legs": "",
                "body_support": "",
            },
            "render_summary": "人物穿灰色长袖睡衣左侧卧在床上",
            "inferred_fields": [],
        }
        plan = scene_planning.compile_scene(project, character, asset, client)
        self.assertEqual(plan["scene_details"], {"location": "床上", "pose": "左侧卧"})
        rules = client.chat_json.call_args.args[0][0]["content"]
        self.assertIn("允许空字符串", rules)
        self.assertNotIn("body_support明确躯干哪一面朝上", rules)
        self.assertNotIn("明确左手和右手分别在哪里", rules)

    def test_summary_not_repeated_with_mechanical_body_details(self):
        character = Character(name="Lin", age="30")
        project = Project(characters=[character])
        asset = {
            "description": "穿灰色睡衣侧卧",
            "scene_plan": {
                "render_summary": "人物穿灰色睡衣左侧卧在床上",
                "scene_details": {
                    "location": "床上",
                    "pose": "左侧卧",
                    "body_support": "左肩与左髋承重",
                    "clothing_details": "灰色睡衣",
                },
            },
        }
        with patch.object(state_assets.prompts, "style_brief", return_value="3D"):
            prompt = state_assets.state_prompt(project, character, asset)
        self.assertEqual(prompt.count("左侧卧"), 1)
        self.assertEqual(prompt.count("灰色睡衣"), 1)
        self.assertNotIn("左肩与左髋承重", prompt)
        self.assertNotIn("背对镜头", prompt)

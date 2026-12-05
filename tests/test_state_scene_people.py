import unittest
from unittest.mock import Mock

from comic_pipeline.models import Character, Project
from comic_pipeline.scene_planning import compile_scene, plan_issues
from comic_pipeline.state_assets import state_prompt
from comic_pipeline.state_policy import personal_state


class StateScenePeople(unittest.TestCase):
    def setUp(self):
        self.person = Character(name="林青", age="30")
        self.other = Character(name="陈明", age="32")
        self.project = Project(characters=[self.person, self.other])

    def test_known_companion_is_valid_appearance_context(self):
        self.assertTrue(
            personal_state(
                {
                    "description": "林青穿蓝色外套坐在沙发左侧，陈明坐在沙发右侧",
                    "scene_details": {"supporting_characters": "陈明坐在沙发右侧看书"},
                },
                self.person,
                self.project.characters,
            )
        )

    def test_taxi_driver_survives_planning_and_final_prompt(self):
        details = {
            "location": "出租车后排靠窗座位",
            "pose": "坐姿，双手放在膝上",
            "clothing_details": "蓝色外套、黑色长裤",
            "supporting_characters": "共两人；林青坐在后排，司机坐在前排驾驶位，双手握方向盘",
        }
        self.assertEqual(plan_issues(details, self.person, self.project.characters), [])
        client = Mock(model="test")
        client.chat_json.return_value = {
            "scene_details": details,
            "render_summary": "林青穿蓝色外套坐在出租车后排",
        }
        asset = {"description": "坐在出租车里，前排有司机"}
        compile_scene(self.project, self.person, asset, client, instruction="保留前排驾驶位的司机")
        prompt = state_prompt(self.project, self.person, asset)
        self.assertIn(details["supporting_characters"], prompt)
        self.assertNotIn("只生成当前角色本人的单人", prompt)
        self.assertNotIn("不纳入画面", prompt)
        self.assertEqual(client.chat_json.call_count, 1)

    def test_two_named_people_have_separate_positions(self):
        asset = {
            "description": "两个人在沙发上坐着",
            "scene_details_source": "manual",
            "scene_details_manual": {
                "location": "客厅沙发",
                "pose": "林青坐在沙发左侧",
                "supporting_characters": "共两人；陈明坐在沙发右侧，双手捧书",
            },
        }
        client = Mock(model="test")
        client.chat_json.return_value = {
            "scene_details": asset["scene_details_manual"],
            "render_summary": "两个人坐着",
        }
        compile_scene(self.project, self.person, asset, client)
        prompt = state_prompt(self.project, self.person, asset)
        self.assertIn("林青坐在沙发左侧", prompt)
        self.assertIn("陈明坐在沙发右侧", prompt)


if __name__ == "__main__":
    unittest.main()

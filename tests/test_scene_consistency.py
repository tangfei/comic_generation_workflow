import copy
import unittest
from unittest.mock import Mock

from comic_pipeline.models import Character, Project
from comic_pipeline.scene_consistency import physical_issues, review_scene
from comic_pipeline.state_assets import state_prompt


class SceneConsistency(unittest.TestCase):
    def setUp(self):
        self.person = Character(name="Lin", age="30")
        self.project = Project(characters=[self.person])

    def asset(self, details):
        return {
            "description": "穿长袖运动服在软垫上休息",
            "image": "old.png",
            "scene_details_source": "manual",
            "scene_details_manual": copy.deepcopy(details),
            "scene_plan": {"scene_details": copy.deepcopy(details)},
        }

    def test_conflicting_supine_pose_is_repaired_then_rechecked(self):
        details = {
            "location": "软垫",
            "pose": "仰卧，双腿抬起",
            "body_orientation": "面部贴床",
            "legs": "双脚着地",
        }
        asset = self.asset(details)
        client = Mock(model="local")
        fixed = {"location": "软垫", "pose": "仰卧，双腿抬起", "body_orientation": "面部朝上"}
        client.chat_json.side_effect = [
            {"consistent": False, "issues": ["朝向和双脚位置冲突"], "scene_details": fixed},
            {
                "consistent": True,
                "issues": [],
                "subject_count": 1,
                "render_summary": "Lin穿长袖运动服在软垫上仰卧，双腿抬起，面部朝上",
            },
        ]
        plan = review_scene(self.project, self.person, asset, client)
        self.assertEqual(client.chat_json.call_count, 2)
        self.assertEqual(plan["scene_details"], fixed)
        self.assertIn("legs", plan["consistency"]["repaired_fields"])
        self.assertIn("仰卧，双腿抬起", state_prompt(self.project, self.person, asset))
        self.assertNotIn("面部贴床", state_prompt(self.project, self.person, asset))
        self.assertEqual(asset["image"], "old.png")
        # Repeating the same validated revision is not another model review.
        review_scene(self.project, self.person, asset, client)
        self.assertEqual(client.chat_json.call_count, 2)

    def test_frame_coordinates_and_other_people_do_not_trigger_false_conflicts(self):
        details = {
            "location": "软垫",
            "pose": "仰卧",
            "camera": "头部位于画面下方，俯拍",
            "supporting_characters": "同伴在旁边俯卧的软垫上，身体独立",
        }
        self.assertEqual(physical_issues(details), [])
        client = Mock(model="local")
        client.chat_json.return_value = {
            "consistent": True,
            "issues": [],
            "subject_count": 2,
            "render_summary": "Lin在软垫上仰卧，同伴在旁边另一张软垫上俯卧，俯拍画面",
        }
        plan = review_scene(self.project, self.person, self.asset(details), client)
        self.assertIn("supporting_characters", plan["scene_details"])

    def test_failed_review_never_mutates_existing_plan_or_image(self):
        asset = self.asset({"location": "床上", "pose": "仰卧", "body_orientation": "面部贴床"})
        original = copy.deepcopy(asset)
        client = Mock(model="local")
        client.chat_json.return_value = {
            "consistent": False,
            "issues": ["冲突"],
            "scene_details": {"location": "床上", "pose": "俯卧"},
        }
        with self.assertRaisesRegex(ValueError, "冲突"):
            review_scene(self.project, self.person, asset, client)
        self.assertEqual(asset, original)

    def test_extra_limbs_are_rejected_for_main_subject_not_two_people(self):
        self.assertTrue(physical_issues({"pose": "三条腿交叉站立"}))
        self.assertEqual(
            physical_issues(
                {"pose": "坐姿", "supporting_characters": "两人在沙发上各坐一侧，共四只手"}
            ),
            [],
        )

    def test_invalid_review_json_cannot_silently_pass(self):
        asset = self.asset({"location": "沙发", "pose": "坐姿"})
        client = Mock(model="local")
        client.chat_json.return_value = {"scene_details": {"pose": "坐姿"}}
        with self.assertRaisesRegex(ValueError, "审校"):
            review_scene(self.project, self.person, asset, client)


if __name__ == "__main__":
    unittest.main()

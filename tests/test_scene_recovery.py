import json
import unittest
from unittest.mock import Mock

from comic_pipeline.models import Character, Project
from comic_pipeline.scene_consistency import review_scene
from comic_pipeline.scene_planning import ambiguous, compile_scene


class SceneRecovery(unittest.TestCase):
    def setUp(self):
        self.person = Character(name="林青")
        self.project = Project(characters=[self.person])
        self.details = {"location": "驾驶座", "pose": "坐姿", "hands": "左手扶方向盘或双手握方向盘"}
        self.asset = {"description": "公路驾驶", "scene_plan": {"scene_details": self.details}}
        self.client = Mock(model="local")

    def test_valid_rewrite_is_checked_and_applied(self):
        self.client.chat_json.return_value = {
            "consistent": True,
            "subject_count": 1,
            "render_summary": "林青坐在驾驶座，双手握方向盘。",
            "scene_details": {**self.details, "hands": "双手握方向盘"},
        }
        plan = review_scene(self.project, self.person, self.asset, self.client)
        self.assertEqual(plan["scene_details"]["hands"], "双手握方向盘")
        self.assertEqual(self.client.chat_json.call_count, 1)

    def test_optional_ambiguity_removed_before_final_review(self):
        def reply(messages, **kwargs):
            candidate = json.loads(messages[-1]["content"])["待核对画面"]
            return {
                "consistent": True,
                "subject_count": 1,
                "render_summary": "林青坐在驾驶座，目视前方。",
                "scene_details": candidate,
            }

        self.client.chat_json.side_effect = reply
        plan = review_scene(self.project, self.person, self.asset, self.client)
        self.assertNotIn("hands", plan["scene_details"])
        self.assertEqual(plan["scene_details"]["pose"], self.details["pose"])
        self.assertEqual(self.client.chat_json.call_count, 3)

    def test_invalid_summary_reports_summary_error(self):
        self.client.chat_json.return_value = {
            "consistent": True,
            "subject_count": 1,
            "render_summary": "先握住方向盘再松手",
        }
        with self.assertRaisesRegex(ValueError, "画面摘要含备选") as result:
            review_scene(self.project, self.person, self.asset, self.client)
        self.assertNotIn("响应缺少", str(result.exception))

    def test_bad_summary_does_not_discard_valid_detail_fields(self):
        self.client.chat_json.return_value = {
            "scene_details": {"location": "窗边椅子", "pose": "坐姿", "gaze": "神情困惑"},
            "render_summary": "坐着或者站起来",
        }
        plan = compile_scene(self.project, self.person, {"description": "在窗边休息"}, self.client)
        self.assertIn("坐姿", plan["render_summary"])
        self.assertFalse(ambiguous(plan["render_summary"]))

    def test_common_words_are_not_alternative_actions(self):
        self.assertFalse(ambiguous("表情困惑"))
        self.assertTrue(ambiguous("双手交叠或抓着椅背"))

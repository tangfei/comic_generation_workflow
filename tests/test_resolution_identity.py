import unittest

from comic_pipeline import prompts
from comic_pipeline.models import Character, Project, Scene, Shot
from comic_pipeline.pipeline import Pipeline
from comic_pipeline.resolution import size_for, validate


class ResolutionIdentityTests(unittest.TestCase):
    def test_presets_and_custom_aspect(self):
        p = Project(settings={"generation_resolution": {"shot": {"preset": "draft"}}})
        self.assertEqual(size_for(p, (1024, 1536)), (512, 768))
        p.settings["generation_resolution"]["shot"] = {
            "preset": "custom",
            "width": 640,
            "height": 960,
        }
        self.assertEqual(size_for(p, (1024, 1024)), (640, 960))
        self.assertEqual(size_for(p, (1536, 768), preserve_ratio=True), (960, 480))

    def test_invalid_dimensions_rejected(self):
        for value in (
            {"preset": "oops"},
            {"preset": "custom", "width": 513},
            {"width": True},
            {"height": 0},
        ):
            with self.assertRaises(ValueError):
                validate(value)

    def test_pipeline_uses_project_setting(self):
        p = Project(settings={"generation_resolution": {"shot": {"preset": "draft"}}})
        size = Pipeline().panel_size_for_shot(p, Shot())
        self.assertLessEqual(max(size), 768)

    def test_anatomy_survives_prompt_and_roundtrip(self):
        c = Character(
            name="林青",
            gender="女",
            age="28岁",
            hard_features={
                "face": "宽颧骨方下颌",
                "nose": "高鼻梁宽鼻翼",
                "lips": "厚下唇清晰唇峰",
                "body": "宽肩窄腰健美曲线",
            },
            feature_overrides={"face": "菱形脸短下巴"},
            creative_brief="成年女性晚宴合体短裙",
        )
        copy = Character.from_dict(c.to_dict())
        lock = prompts.character_feature_lock(copy)
        for word in ("菱形脸短下巴", "高鼻梁宽鼻翼", "厚下唇清晰唇峰", "宽肩窄腰健美曲线"):
            self.assertIn(word, lock)
        messages = prompts.character_design_prompt(copy, Project(characters=[copy]))
        self.assertIn(c.creative_brief, messages[-1]["content"])

    def test_faces_collide_despite_different_clothes(self):
        features = {"face": "鹅蛋脸尖下巴", "eyes": "大杏眼", "nose": "小巧直鼻"}
        a = Character(name="甲", hard_features={**features, "outfit": "红裙"})
        b = Character(name="乙", hard_features={**features, "outfit": "黑衣"})
        pairs = Pipeline().character_collisions(Project(characters=[a, b]), only_ids=[a.id])
        self.assertTrue(pairs)
        self.assertFalse(pairs[0]["resolved"])

    def test_storyboard_id_references_become_names(self):
        from comic_pipeline.chapters import ensure_storyboard_coverage

        c = Character(name="林晚")
        p = Project(
            characters=[c],
            continuous_cells=[
                {"cell": 1, "characters": [c.id], "character_ids": [c.id], "subject_action": "开门"}
            ],
        )
        ensure_storyboard_coverage(p)
        self.assertEqual(p.shots[0].characters, ["林晚"])
        self.assertEqual(p.shots[0].character_ids, [c.id])

    def test_qwen_surfaces_execution_error(self):
        from unittest.mock import Mock

        from comic_pipeline.qwenedit import QwenEditClient

        client = QwenEditClient()
        response = Mock()
        response.json.return_value = {
            "ours": {
                "status": {
                    "status_str": "error",
                    "messages": [["execution_error", {"exception_message": "missing checkpoint"}]],
                }
            }
        }
        client.session = Mock()
        client.session.get.return_value = response
        with self.assertRaisesRegex(RuntimeError, "missing checkpoint"):
            client._wait_result("ours", 1)

    def test_seed_unique_and_stable_per_identity(self):
        a, b = Character(id="adult-a"), Character(id="adult-b")
        seed = a.generation_seed()
        self.assertNotEqual(seed, b.generation_seed())
        self.assertEqual(seed, Character.from_dict(a.to_dict()).generation_seed())

    def test_complete_outfit_overrides_old_design(self):
        c = Character(
            name="成年角色",
            age="28岁",
            design="【服装风格】灰色风衣，下装：宽松长裤。",
            feature_overrides={"outfit": "珍珠白无袖贴身短裙，薄黑丝袜，黑色高跟鞋"},
        )
        lock = prompts.character_feature_lock(c)
        self.assertIn("薄黑丝袜", lock)
        self.assertIn("高跟鞋", lock)
        self.assertNotIn("宽松长裤", lock)

    def test_scene_serializer(self):
        from comic_api.server import serialize_scene

        self.assertEqual(serialize_scene(Scene(name="房间"))["name"], "房间")

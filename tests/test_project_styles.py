import unittest
from unittest.mock import patch

from comic_api import project_styles
from comic_pipeline.models import Project


class ProjectStyles(unittest.TestCase):
    def setUp(self):
        self.catalog = {
            "default": "cg",
            "styles": [
                {
                    "id": "cg",
                    "name": "游戏CG",
                    "prompt": "PBR 3D",
                    "enabled": True,
                    "reference_image": "sample.png",
                },
                {"id": "ink", "name": "水墨", "prompt": "ink drawing", "enabled": True},
                {"id": "off", "name": "旧画风", "prompt": "old", "enabled": False},
            ],
        }
        self.read = patch.object(project_styles.style_registry, "read", return_value=self.catalog)
        self.read.start()
        self.sync = patch.object(project_styles.style_registry, "sync")
        self.sync.start()

    def tearDown(self):
        self.read.stop()
        self.sync.stop()

    def test_default_is_saved_as_explicit_style_snapshot(self):
        p = Project()
        project_styles.apply(p, "")
        self.assertEqual(p.style, "cg")
        self.assertEqual(p.style_detail, "PBR 3D")
        self.assertFalse(p.style_auto)
        self.catalog["default"] = "ink"
        self.assertEqual(project_styles.info(p)["style"], "cg")

    def test_preview_and_style_name(self):
        p = Project()
        project_styles.apply(p, "cg")
        self.assertEqual(project_styles.info(p)["style_name"], "游戏CG")
        self.assertEqual(project_styles.info(p)["style_reference_image"], "sample.png")

    def test_disabled_or_deleted_style_cannot_be_applied(self):
        for name in ["off", "missing"]:
            with self.assertRaises(ValueError):
                project_styles.apply(Project(), name)
        self.catalog["styles"][1]["deleted_at"] = 1
        with self.assertRaises(ValueError):
            project_styles.apply(Project(), "ink")

    def test_switch_clears_old_handraw_binding_without_deleting_assets(self):
        p = Project(
            style_id="old",
            style_ref_path="old.png",
            style_trigger="old-trigger",
            style_color_ids=["red"],
        )
        project_styles.apply(p, "ink")
        self.assertEqual(p.style_id, "")
        self.assertEqual(p.style_ref_path, "")
        self.assertEqual(p.style_detail, "ink drawing")

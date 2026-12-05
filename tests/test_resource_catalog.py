import unittest
from pathlib import Path

from comic_pipeline import resource_studio
from comic_pipeline import settings as config


class ResourceCatalogTests(unittest.TestCase):
    def test_registered_resources_exist(self):
        for resource in resource_studio.RESOURCES:
            with self.subTest(path=resource["path"]):
                self.assertTrue((Path(config.BASE_DIR) / resource["path"]).is_file())

    def test_style_catalog_matches_prompt_map(self):
        self.assertEqual(set(config.STYLE_PRESETS), set(config.STYLE_PROMPT_MAP))
        self.assertEqual(config.STYLE_PROMPT_MAP["写实3D数字人"], config.CG_STYLE_PROMPT)

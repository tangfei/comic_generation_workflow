import tempfile
import unittest
from pathlib import Path

from comic_pipeline import style_registry


class StyleRegistryTests(unittest.TestCase):
    def test_builtin_cg_and_persistent_custom_edit(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "styles.json"
            initial = style_registry.read(path)
            self.assertEqual(initial["default"], style_registry.CG)
            data = style_registry.save(
                {"style": {"name": "Watercolor", "prompt": "watercolor", "enabled": True}}, path
            )
            sid = data["styles"][-1]["id"]
            style_registry.save(
                {
                    "style": {
                        "id": sid,
                        "name": "Watercolor edited",
                        "prompt": "new prompt",
                        "enabled": False,
                    }
                },
                path,
            )
            item = style_registry.read(path)["styles"][-1]
            self.assertFalse(item["enabled"])
            self.assertEqual(item["prompt"], "new prompt")
            with self.assertRaises(ValueError):
                style_registry.save({"default": sid}, path)
            with self.assertRaises(ValueError):
                style_registry.save(
                    {
                        "style": {
                            "id": style_registry.CG,
                            "name": "CG",
                            "prompt": "cg",
                            "enabled": False,
                        }
                    },
                    path,
                )
            self.assertEqual(style_registry.read(path)["default"], style_registry.CG)

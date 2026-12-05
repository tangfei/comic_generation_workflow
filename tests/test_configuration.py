import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from comic_pipeline import settings as config


class TextKeyTests(unittest.TestCase):
    def test_explicit_key_precedes_key_file(self):
        with patch.dict(
            os.environ, {"TEXT_API_KEY": "explicit", "TEXT_API_KEY_FILE": "missing"}, clear=True
        ):
            self.assertEqual(config.text_api_key(), "explicit")

    def test_key_file_and_missing_file(self):
        with tempfile.TemporaryDirectory() as directory:
            file = Path(directory) / "key"
            file.write_text("test-only-key\n", encoding="utf-8")
            with patch.dict(os.environ, {"TEXT_API_KEY_FILE": str(file)}, clear=True):
                self.assertEqual(config.text_api_key(), "test-only-key")
            file.unlink()
            with patch.dict(os.environ, {"TEXT_API_KEY_FILE": str(file)}, clear=True):
                self.assertEqual(config.text_api_key(), "")

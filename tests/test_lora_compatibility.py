import json
import os
import struct
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from comic_api.lora_compatibility import inspect


class LoRACompatibility(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.env = patch.dict(os.environ, {"COMIC_LORA_DIR": str(self.root)})
        self.env.start()

    def tearDown(self):
        self.env.stop()
        self.tmp.cleanup()

    def write(self, base, width, fused=False):
        header = {
            "__metadata__": {"ss_base_model_version": base},
            "diffusion_model.transformer_blocks.0.attn.to_q.lora_A.weight": {"shape": [32, width]},
        }
        if fused:
            header["diffusion_model.transformer_blocks.0.img_mlp.gate_up.lora_A.weight"] = {
                "shape": [32, 4096]
            }
        data = json.dumps(header).encode()
        (self.root / "test.safetensors").write_bytes(struct.pack("<Q", len(data)) + data)

    def test_qwen_21_matches_and_fused_format_is_reported(self):
        self.write("qwen_image_2", 4096, True)
        result = inspect("test.safetensors")
        self.assertTrue(result["compatible"])
        self.assertTrue(result["needs_conversion"])

    def test_old_qwen_and_mismatched_dimensions_rejected(self):
        self.write("qwen_image", 3072)
        self.assertFalse(inspect("test.safetensors")["compatible"])
        self.write("qwen_image_2", 3072)
        self.assertFalse(inspect("test.safetensors")["compatible"])

    def test_bad_files_and_paths_rejected(self):
        self.assertFalse(inspect("../outside.safetensors")["compatible"])
        self.assertFalse(inspect("missing.safetensors")["compatible"])
        (self.root / "test.safetensors").write_bytes(b"bad")
        self.assertFalse(inspect("test.safetensors")["compatible"])

    def test_unmounted_directory_is_explicitly_unknown(self):
        with patch.dict(os.environ, {"COMIC_LORA_DIR": str(self.root / "absent")}):
            self.assertIsNone(inspect("test.safetensors")["compatible"])

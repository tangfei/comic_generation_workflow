import os
import unittest
from unittest.mock import patch

from comic_pipeline.qwen_sampling import resolve
from comic_pipeline.qwenedit import QwenEditClient


class QwenSampling(unittest.TestCase):
    def test_standard_and_turbo_do_not_share_fixed_eight_steps(self):
        with patch.dict(os.environ, {"QWEN_IMAGE_STEPS": "0"}):
            self.assertEqual(resolve(8, "Qwen-Image-2.1.safetensors")["steps"], 40)
            self.assertEqual(resolve(8, "Qwen-Image-2.1-Turbo.safetensors")["steps"], 8)

    def test_explicit_system_override_and_workflow_request_are_preserved(self):
        with patch.dict(os.environ, {"QWEN_IMAGE_STEPS": "24"}):
            self.assertEqual(resolve(8, "standard.safetensors")["steps"], 24)
        with patch.dict(os.environ, {"QWEN_IMAGE_STEPS": "0"}):
            self.assertEqual(resolve(16, "standard.safetensors")["steps"], 16)

    def test_actual_graph_uses_effective_steps_and_records_them(self):
        client = QwenEditClient.__new__(QwenEditClient)
        client.loras = []
        graph = {
            "1": {"class_type": "UNETLoader", "inputs": {}},
            "6": {"class_type": "KSampler", "inputs": {"steps": 8, "cfg": 1.0}},
        }
        with (
            patch.dict(
                os.environ,
                {"QWEN_IMAGE_STEPS": "0", "QWEN_IMAGE_MODEL": "Qwen-Image-2.1.safetensors"},
            ),
            patch("comic_pipeline.loras.inject", side_effect=lambda graph, *a: graph),
        ):
            client._prepare_graph(graph)
        self.assertEqual(graph["6"]["inputs"]["steps"], 40)
        self.assertEqual(client.last_sampling["steps"], 40)

    def test_invalid_global_steps_fail_before_submitting_image_task(self):
        with patch.dict(os.environ, {"QWEN_IMAGE_STEPS": "101"}):
            with self.assertRaises(ValueError):
                resolve()


if __name__ == "__main__":
    unittest.main()

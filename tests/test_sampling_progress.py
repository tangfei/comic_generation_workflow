import unittest

from comic_api.image_progress import merge_progress_event


class SamplingProgress(unittest.TestCase):
    def test_node_changes_keep_completed_sampling_counter(self):
        sampled = merge_progress_event({}, "progress", {"prompt_id": "one", "value": 24, "max": 24})
        decoding = merge_progress_event(sampled, "executing", {"prompt_id": "one", "node": "vae"})
        self.assertEqual(
            (decoding["stage"], decoding["step"], decoding["total"]), ("decoding", 24, 24)
        )

    def test_next_prompt_clears_previous_counter(self):
        earlier = {"prompt_id": "one", "stage": "finalizing", "step": 28, "total": 28}
        self.assertIsNone(merge_progress_event(earlier, "executing", {"prompt_id": "one"}))
        next_prompt = merge_progress_event(earlier, "execution_start", {"prompt_id": "two"})
        self.assertNotIn("step", next_prompt)
        self.assertEqual(next_prompt["stage"], "executing")

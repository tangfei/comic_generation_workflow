import unittest
from unittest.mock import Mock, patch

import requests

from comic_api import task_queue
from comic_pipeline.comfy_queue import wait_for_prompt


class OrphanWait(unittest.TestCase):
    def response(self, data):
        result = Mock()
        result.json.return_value = data
        return result

    def test_cancelled_missing_prompt_releases_without_interrupt(self):
        session = Mock()
        session.get.side_effect = [
            self.response({}),
            self.response({"queue_running": [], "queue_pending": []}),
        ]
        with patch.object(task_queue, "cancellation_requested", return_value=True):
            with self.assertRaises(task_queue.Cancelled):
                wait_for_prompt(session, "http://comfy", "gone", 900, interval=0)
        session.post.assert_not_called()

    def test_missing_prompt_stops_after_grace_period(self):
        session = Mock()
        session.get.side_effect = [
            self.response({}),
            self.response({}),
            self.response({}),
            self.response({}),
        ]
        with (
            patch.object(task_queue, "cancellation_requested", return_value=False),
            patch("comic_pipeline.comfy_queue.time.monotonic", side_effect=[0, 0, 31]),
            patch("comic_pipeline.comfy_queue.time.sleep"),
        ):
            with self.assertRaisesRegex(RuntimeError, "消失"):
                wait_for_prompt(session, "http://comfy", "gone", 900)
        session.post.assert_not_called()

    def test_cancelled_disconnected_wait_returns_without_retrying(self):
        session = Mock()
        session.get.side_effect = requests.ConnectionError("offline")
        with patch.object(task_queue, "cancellation_requested", return_value=True):
            with self.assertRaises(task_queue.Cancelled):
                wait_for_prompt(session, "http://comfy", "gone", 900)
        self.assertEqual(session.get.call_count, 1)

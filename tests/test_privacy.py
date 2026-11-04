import unittest
from unittest.mock import patch

from app.privacy import (
    RATE_LIMIT_REQUESTS,
    allow_request,
    new_request_id,
)
from app import tts


class PrivacySafeguardTests(unittest.TestCase):
    def test_request_ids_are_nonempty_and_unique(self):
        first = new_request_id()
        second = new_request_id()
        self.assertTrue(first)
        self.assertNotEqual(first, second)

    def test_rate_limit_blocks_after_configured_window_quota(self):
        client_id = "privacy-test-client"
        for _ in range(RATE_LIMIT_REQUESTS):
            self.assertTrue(allow_request(client_id))
        self.assertFalse(allow_request(client_id))

    @patch("app.tts.gTTS")
    def test_audio_is_served_from_memory_without_filesystem_path(self, mock_tts):
        mock_tts.return_value.write_to_fp.side_effect = lambda output: output.write(b"mp3")
        filename = tts.text_to_speech_urdu("محفوظ پیغام")
        self.assertEqual(tts.get_audio(filename), b"mp3")
        self.assertFalse(filename.startswith("/"))


if __name__ == "__main__":
    unittest.main()

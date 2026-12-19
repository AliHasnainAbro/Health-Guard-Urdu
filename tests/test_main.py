import os
import unittest
from unittest.mock import patch


with patch.dict(
    os.environ,
    {
        "SUPABASE_URL": "https://example.supabase.co",
        "SUPABASE_SERVICE_KEY": "test-key",
    },
):
    from app import main


class ClaimResponseTests(unittest.TestCase):
    @patch("app.main.record_classification")
    @patch("app.main.record_failure")
    @patch("app.main.text_to_speech_urdu", side_effect=RuntimeError("TTS unavailable"))
    @patch(
        "app.main.classify_claim",
        return_value={
            "category": "ویکسین",
            "confidence_score": 80,
            "counter_message_urdu": "یہ ایک آزمائشی پیغام ہے",
            "knowledge_base_match": False,
            "retrieved_sources": [],
            "cultural_framing_detected": [],
            "needs_clarification": False,
        },
    )
    @patch("app.main.allow_request", return_value=True)
    def test_classification_is_returned_when_audio_generation_fails(
        self, _allow_request, _classify_claim, _tts, record_failure, _record_classification
    ):
        request = type(
            "RequestStub",
            (),
            {"client": type("ClientStub", (), {"host": "test-client"})()},
        )()

        response = main.check_claim(request, "یہ ایک آزمائشی دعویٰ ہے")
        body = response.body.decode("utf-8")

        self.assertEqual(response.status_code, 200)
        self.assertIn("ویکسین", body)
        self.assertIn("یہ ایک آزمائشی پیغام ہے", body)
        self.assertIn("Audio is temporarily unavailable", body)
        self.assertNotIn("<audio controls", body)
        self.assertIn("not an independently validated probability", body)
        self.assertIn("not a diagnosis or medical advice", body)
        record_failure.assert_called_once_with("audio_failures")


if __name__ == "__main__":
    unittest.main()

import json
import os
import unittest
from types import SimpleNamespace
import requests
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
    @staticmethod
    def make_request(accept=""):
        return SimpleNamespace(
            client=SimpleNamespace(host="test-client"),
            headers={"accept": accept},
        )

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
        response = main.check_claim(
            self.make_request(), "یہ ایک آزمائشی دعویٰ ہے"
        )
        body = response.body.decode("utf-8")

        self.assertEqual(response.status_code, 200)
        self.assertIn("ویکسین", body)
        self.assertIn("یہ ایک آزمائشی پیغام ہے", body)
        self.assertIn("Audio is temporarily unavailable", body)
        self.assertNotIn("<audio controls", body)
        self.assertIn("not an independently validated probability", body)
        self.assertIn("not a diagnosis or medical advice", body)
        record_failure.assert_called_once_with("audio_failures")

    @patch("app.main.record_classification")
    @patch("app.main.text_to_speech_urdu", return_value="sample.mp3")
    @patch(
        "app.main.classify_claim",
        return_value={
            "category": "پولیو ویکسین",
            "confidence_score": 82,
            "counter_message_urdu": "یہ ایک آزمائشی پیغام ہے",
            "knowledge_base_match": True,
            "retrieved_sources": [
                {"title": "WHO source", "source_url": "WHO report ||| https://example.org/report"}
            ],
            "cultural_framing_detected": ["anti-vaccine"],
            "needs_clarification": False,
        },
    )
    @patch("app.main.allow_request", return_value=True)
    def test_json_response_contains_result_sources_and_audio_url(
        self, _allow_request, _classify_claim, _tts, _record_classification
    ):
        response = main.check_claim(
            self.make_request("application/json"),
            "یہ ایک آزمائشی دعویٰ ہے",
        )
        body = json.loads(response.body)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.media_type, "application/json")
        self.assertEqual(body["category"], "پولیو ویکسین")
        self.assertEqual(body["confidence_score"], 82)
        self.assertEqual(body["retrieved_sources"][0]["title"], "WHO source")
        self.assertEqual(body["audio_url"], "/audio/sample.mp3")

    @patch("app.main.record_failure")
    @patch("app.main.classify_claim")
    @patch("app.main.allow_request", return_value=True)
    def test_pipeline_failure_logs_safe_stage_and_status(
        self, _allow_request, classify_claim, _record_failure
    ):
        provider_error = requests.HTTPError("sensitive provider detail")
        provider_error.response = SimpleNamespace(status_code=401)
        classify_claim.side_effect = main.ClaimPipelineStageError(
            "llm_classification", provider_error
        )

        with self.assertLogs("app.main", level="ERROR") as captured:
            with self.assertRaises(main.HTTPException):
                main.check_claim(self.make_request(), "test claim")

        log_message = captured.output[0]
        self.assertIn("stage=llm_classification", log_message)
        self.assertIn("exception_type=HTTPError", log_message)
        self.assertIn("provider_status=401", log_message)
        self.assertNotIn("sensitive provider detail", log_message)
        self.assertNotIn("test claim", log_message)


if __name__ == "__main__":
    unittest.main()

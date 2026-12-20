import os
import unittest
from types import SimpleNamespace
from unittest.mock import patch


with patch.dict(
    os.environ,
    {
        "SUPABASE_URL": "https://example.supabase.co",
        "SUPABASE_SERVICE_KEY": "test-key",
    },
):
    from app import rag
    from app.embedding_config import EMBEDDING_DIMENSION, EMBEDDING_MODEL_NAME
    from services.embedding import main as embedding_service


class VectorRetrievalTests(unittest.TestCase):
    @patch("app.rag.requests.post")
    def test_embedding_client_checks_model_and_vector_size(self, post):
        post.return_value.raise_for_status.return_value = None
        post.return_value.json.return_value = {
            "model": EMBEDDING_MODEL_NAME,
            "embedding": [0.25] * EMBEDDING_DIMENSION,
        }
        with (
            patch.object(rag, "EMBEDDING_API_URL", "http://embedding/embed"),
            patch.object(rag, "EMBEDDING_API_TOKEN", "test-token"),
        ):
            vector = rag.get_query_embedding("پولیو ویکسین")

        self.assertEqual(len(vector), EMBEDDING_DIMENSION)
        post.assert_called_once_with(
            "http://embedding/embed",
            headers={"Authorization": "Bearer test-token"},
            json={"text": "پولیو ویکسین"},
            timeout=30,
        )

    @patch("app.rag.requests.post")
    def test_embedding_client_rejects_vectors_from_another_model(self, post):
        post.return_value.raise_for_status.return_value = None
        post.return_value.json.return_value = {
            "model": "different-model",
            "embedding": [0.25] * EMBEDDING_DIMENSION,
        }
        with (
            patch.object(rag, "EMBEDDING_API_URL", "http://embedding/embed"),
            patch.object(rag, "EMBEDDING_API_TOKEN", "test-token"),
            self.assertRaisesRegex(RuntimeError, "unexpected model"),
        ):
            rag.get_query_embedding("polio claim")

    @patch("app.rag.get_query_embedding", return_value=[0.1] * EMBEDDING_DIMENSION)
    @patch("app.rag.get_supabase")
    def test_retrieval_uses_rpc_and_filters_topic_and_threshold(
        self, get_supabase, _get_embedding
    ):
        client = get_supabase.return_value
        client.rpc.return_value.execute.return_value.data = [
            {"title": "Polio source", "category": "polio_vaccine", "similarity": 0.68},
            {"title": "Injection source", "category": "injection", "similarity": 0.91},
            {"title": "Vaccine source", "category": "general_vaccine", "similarity": 0.61},
            {"title": "Weak match", "category": "polio_vaccine", "similarity": 0.52},
            {"title": "Home remedy", "category": "home_remedy", "similarity": 0.84},
        ]

        with patch.object(rag, "RETRIEVAL_BACKEND", "pgvector"):
            documents = rag.retrieve_context("polio claim", top_k=2, topic="vaccination")

        self.assertEqual([document["title"] for document in documents], [
            "Polio source",
            "Vaccine source",
        ])
        client.rpc.assert_called_once_with(
            "match_healthguard_kb",
            {
                "query_embedding": [0.1] * EMBEDDING_DIMENSION,
                "match_count": rag.MAX_RETRIEVAL_CANDIDATES,
            },
        )

    @patch("app.rag.get_supabase")
    def test_rollout_fallback_uses_token_overlap(self, get_supabase):
        client = get_supabase.return_value
        client.table.return_value.select.return_value.execute.return_value.data = [
            {
                "title": "Polio vaccine",
                "category": "polio_vaccine",
                "content_urdu": "Polio vaccine prevents disease",
            },
            {
                "title": "Injection",
                "category": "injection",
                "content_urdu": "Injection safety",
            },
        ]

        with patch.object(rag, "RETRIEVAL_BACKEND", "token_overlap"):
            documents = rag.retrieve_context(
                "polio vaccine claim", top_k=2, topic="vaccination"
            )

        self.assertEqual([document["title"] for document in documents], ["Polio vaccine"])
        client.rpc.assert_not_called()

    @patch.dict(os.environ, {"EMBEDDING_API_TOKEN": "service-secret"})
    @patch("services.embedding.main._load_model")
    def test_embedding_service_requires_token_and_returns_model_vector(self, load_model):
        load_model.return_value.encode.return_value.tolist.return_value = [
            0.1
        ] * EMBEDDING_DIMENSION
        request = SimpleNamespace(headers={"Authorization": "Bearer service-secret"})

        response = embedding_service.embed(
            embedding_service.EmbeddingRequest(text="polio claim"),
            request,
        )

        self.assertEqual(response["model"], EMBEDDING_MODEL_NAME)
        self.assertEqual(len(response["embedding"]), EMBEDDING_DIMENSION)
        load_model.assert_called_once_with()

    @patch.dict(os.environ, {"EMBEDDING_API_TOKEN": "service-secret"})
    @patch("services.embedding.main._load_model")
    def test_embedding_service_rejects_invalid_token(self, load_model):
        request = SimpleNamespace(headers={"Authorization": "Bearer wrong"})
        with self.assertRaises(embedding_service.HTTPException) as raised:
            embedding_service.embed(
                embedding_service.EmbeddingRequest(text="polio claim"),
                request,
            )

        self.assertEqual(raised.exception.status_code, 401)
        load_model.assert_not_called()


if __name__ == "__main__":
    unittest.main()

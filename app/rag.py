"""
Core RAG classification pipeline: Urdu claim in -> retrieved context -> LLM
classification with cultural framing checks -> structured output.
"""

import json
import logging
import math
import os
import re
import time

import requests
from dotenv import load_dotenv
from supabase import create_client

from app.embedding_config import EMBEDDING_DIMENSION, EMBEDDING_MODEL_NAME
from app.lexicon import interpret_claim

load_dotenv()

logger = logging.getLogger(__name__)

SUPABASE_URL = os.environ["SUPABASE_URL"]
SUPABASE_SERVICE_KEY = os.environ["SUPABASE_SERVICE_KEY"]
LLM_API_KEY = os.environ.get("LLM_API_KEY", "")
LLM_BASE_URL = os.environ.get(
    "LLM_BASE_URL",
    "https://ws-de23fer3gmw7ckpd.ap-southeast-1.maas.aliyuncs.com/compatible-mode/v1",
).rstrip("/")
LLM_MODEL = os.environ.get("LLM_MODEL", "qwen3.7-max-2026-06-08")
LLM_FALLBACK_MODEL = os.environ.get("LLM_FALLBACK_MODEL", "").strip()

# Safe rollout default keeps existing deployments working until the private service
# and database RPC are configured. Switch to pgvector after both are ready.
RETRIEVAL_BACKEND = os.environ.get("RETRIEVAL_BACKEND", "token_overlap").strip().lower()
if RETRIEVAL_BACKEND not in {"token_overlap", "pgvector"}:
    raise RuntimeError("RETRIEVAL_BACKEND must be 'token_overlap' or 'pgvector'")
if RETRIEVAL_BACKEND == "token_overlap":
    logger.warning("RETRIEVAL_BACKEND=token_overlap; pgvector retrieval is not active")

# Both cutoffs are provisional and require calibration against labeled claims.
TOKEN_RELEVANCE_THRESHOLD = 0.45
VECTOR_RELEVANCE_THRESHOLD = 0.55
RELEVANCE_THRESHOLD = (
    VECTOR_RELEVANCE_THRESHOLD if RETRIEVAL_BACKEND == "pgvector" else TOKEN_RELEVANCE_THRESHOLD
)
MAX_RETRIEVAL_CANDIDATES = 50
EMBEDDING_API_URL = os.environ.get("EMBEDDING_API_URL", "").strip()
EMBEDDING_API_TOKEN = os.environ.get("EMBEDDING_API_TOKEN", "")

_supabase = None


class ClaimPipelineStageError(RuntimeError):
    def __init__(self, stage: str, cause: Exception):
        self.stage = stage
        self.cause = cause
        super().__init__(stage)


def get_supabase():
    global _supabase
    if _supabase is None:
        _supabase = create_client(SUPABASE_URL, SUPABASE_SERVICE_KEY)
    return _supabase


def get_query_embedding(text: str) -> list[float]:
    """Request a same-model vector from the private embedding service."""
    if not EMBEDDING_API_URL or not EMBEDDING_API_TOKEN:
        raise RuntimeError("Embedding service URL and token must be configured")

    response = requests.post(
        EMBEDDING_API_URL,
        headers={"Authorization": f"Bearer {EMBEDDING_API_TOKEN}"},
        json={"text": text},
        timeout=30,
    )
    response.raise_for_status()
    payload = response.json()
    if payload.get("model") != EMBEDDING_MODEL_NAME:
        raise RuntimeError("Embedding service returned an unexpected model")

    embedding = payload.get("embedding")
    if not isinstance(embedding, list) or len(embedding) != EMBEDDING_DIMENSION:
        raise RuntimeError("Embedding service returned an invalid vector dimension")
    if any(isinstance(value, bool) or not isinstance(value, (int, float)) for value in embedding):
        raise RuntimeError("Embedding service returned non-numeric vector values")
    vector = [float(value) for value in embedding]
    if any(not math.isfinite(value) for value in vector):
        raise RuntimeError("Embedding service returned non-finite vector values")
    return vector


def retrieve_context(claim: str, top_k: int = 3, topic: str | None = None) -> list[dict]:
    if not claim.strip():
        return []

    if RETRIEVAL_BACKEND == "pgvector":
        return _retrieve_vector_context(claim, top_k, topic)
    return _retrieve_token_overlap_context(claim, top_k, topic)


def _retrieve_vector_context(
    claim: str, top_k: int, topic: str | None
) -> list[dict]:
    """Retrieve semantically similar knowledge-base rows through pgvector."""
    query_embedding = get_query_embedding(claim)
    result = get_supabase().rpc(
        "match_healthguard_kb",
        {
            "query_embedding": query_embedding,
            "match_count": MAX_RETRIEVAL_CANDIDATES,
        },
    ).execute()
    ranked = []
    for document in result.data or []:
        if topic in {"vaccination", "injection"} and not _category_matches_topic(
            document.get("category", ""), topic
        ):
            continue
        similarity = float(document.get("similarity", 0))
        if similarity >= VECTOR_RELEVANCE_THRESHOLD:
            ranked.append({**document, "similarity": similarity})
    ranked.sort(key=lambda document: document["similarity"], reverse=True)
    return ranked[:max(0, top_k)]


def _retrieve_token_overlap_context(
    claim: str, top_k: int, topic: str | None
) -> list[dict]:
    """Keep the original lightweight retrieval available during service rollout."""
    query_tokens = _content_tokens(claim)
    if not query_tokens:
        return []

    result = get_supabase().table("healthguard_kb").select(
        "id,title,category,content_urdu,source_url,is_direct_urdu_source"
    ).execute()
    ranked = []
    for document in result.data:
        if topic in {"vaccination", "injection"} and not _category_matches_topic(
            document.get("category", ""), topic
        ):
            continue
        document_text = " ".join(
            str(document.get(field, "")) for field in ("title", "category", "content_urdu")
        )
        document_tokens = _content_tokens(document_text)
        if not document_tokens:
            continue
        similarity = len(query_tokens & document_tokens) / len(query_tokens)
        if similarity >= TOKEN_RELEVANCE_THRESHOLD:
            ranked.append({**document, "similarity": similarity})

    ranked.sort(key=lambda document: document["similarity"], reverse=True)
    return ranked[:max(0, top_k)]


def _category_matches_topic(category: str, topic: str) -> bool:
    category_text = str(category).casefold()
    if topic == "vaccination":
        return any(term in category_text for term in ("vaccine", "vaccination", "polio", "immun"))
    return "injection" in category_text


def _content_tokens(text: str) -> set[str]:
    """Return meaningful Urdu/Latin tokens for the rollout fallback."""
    tokens = set(re.findall(r"[\w\u0600-\u06FF]+", text.lower(), re.UNICODE))
    stop_words = {
        "اور", "کے", "کی", "کا", "سے", "میں", "ہے", "ہیں", "کو", "یہ", "کہ",
        "ایک", "پر", "نے", "the", "and", "of", "to", "is", "are", "a", "an",
    }
    return tokens - stop_words


def _retrieve_for_claim(claim: str, topic: str | None) -> list[dict]:
    try:
        return retrieve_context(claim, top_k=3, topic=topic)
    except Exception as exc:
        raise ClaimPipelineStageError("knowledge_base_retrieval", exc) from exc


def call_llm(prompt: str, expect_json: bool = True) -> str:
    """Call the configured OpenAI-compatible multilingual LLM provider."""
    if not LLM_API_KEY:
        raise RuntimeError("LLM_API_KEY not set in .env")

    if expect_json:
        system_content = (
            "You are a health misinformation classifier for Pakistani "
            "Lady Health Workers. Always respond with valid JSON only — "
            "no markdown fences, no explanation, no extra text."
        )
    else:
        system_content = (
            "You are a precise Urdu text converter. Respond with only the "
            "converted text — no explanation, no quotes, no extra text."
        )

    request_url = f"{LLM_BASE_URL}/chat/completions"
    request_headers = {
        "Authorization": f"Bearer {LLM_API_KEY}",
        "Content-Type": "application/json",
    }
    models = [LLM_MODEL]
    if LLM_FALLBACK_MODEL and LLM_FALLBACK_MODEL != LLM_MODEL:
        models.append(LLM_FALLBACK_MODEL)

    resp = None
    last_request_error = None
    for model in models:
        payload = {
            "model": model,
            "messages": [
                {"role": "system", "content": system_content},
                {"role": "user", "content": prompt},
            ],
            "temperature": 0.1,
        }
        if expect_json:
            payload["response_format"] = {"type": "json_object"}

        for attempt in range(3):
            try:
                resp = requests.post(
                    request_url,
                    headers=request_headers,
                    json=payload,
                    timeout=45,
                )
                last_request_error = None
            except requests.RequestException as exc:
                last_request_error = exc
                if attempt < 2:
                    time.sleep(2 ** attempt)
                continue
            if resp.ok:
                break
            if expect_json and resp.status_code in (400, 404, 422):
                # Some OpenAI-compatible providers do not implement response_format.
                # The prompt still requires JSON, and classify_claim validates it.
                payload.pop("response_format", None)
                continue
            if resp.status_code not in (429, 500, 502, 503, 504):
                break
            if attempt < 2:
                time.sleep(2 ** attempt)
        if resp.ok:
            break

    if resp is None and last_request_error is not None:
        raise last_request_error
    if not resp.ok:
        detail = resp.text[:500].replace("\n", " ")
        raise requests.HTTPError(
            f"{resp.status_code} from LLM provider: {detail}",
            response=resp,
        )
    return resp.json()["choices"][0]["message"]["content"]


def is_roman_script(text: str) -> bool:
    """True if text is predominantly Latin script (Roman Urdu/English), False if Urdu script."""
    urdu_chars = len(re.findall(r"[\u0600-\u06FF]", text))
    latin_chars = len(re.findall(r"[a-zA-Z]", text))
    return latin_chars > urdu_chars


NORMALIZATION_PROMPT_TEMPLATE = """درج ذیل متن رومن اردو (لاطینی رسم الخط) یا انگریزی میں لکھا گیا صحت سے متعلق دعویٰ ہے۔ اسے معیاری اردو رسم الخط میں تبدیل کریں۔

اہم: انگریزی طبی الفاظ کے لیے اردو میں رائج معیاری الفاظ استعمال کریں، آواز کے مطابق نہیں، اور اصل متن کا مطلب بالکل برقرار رکھیں۔ مثال کے طور پر:
- "polio vaccine se bachay banjh ho jate hain" ← "پولیو ویکسین سے بچے بانجھ ہو جاتے ہیں"
- "ulama ne is se mana kiya hai" ← "علما نے اس سے منع کیا ہے"
- "yeh dawa mehfooz hai" ← "یہ دوا محفوظ ہے"
- "drops" کے لیے "قطرے"، "vaccine" کے لیے "ویکسین"، "medicine" کے لیے "دوا"

اگر متن پہلے سے اردو رسم الخط میں ہے تو اسے بغیر تبدیلی کے واپس کریں۔ صرف تبدیل شدہ اردو متن واپس کریں، کوئی اضافی وضاحت نہیں۔

متن: {text}
"""


def normalize_claim(claim: str) -> str:
    """Transliterate Roman Urdu / English health claims into Urdu script before retrieval."""
    prompt = NORMALIZATION_PROMPT_TEMPLATE.format(text=claim)
    try:
        normalized = call_llm(prompt, expect_json=False).strip()
    except requests.RequestException:
        normalized = claim
    return normalized or claim


def to_urdu_script(text: str) -> str:
    """Convert Roman Urdu text to Urdu script — used to ensure TTS always gets proper Urdu script input."""
    prompt = (
        "درج ذیل متن کو اردو رسم الخط میں تبدیل کریں۔ "
        "صرف تبدیل شدہ متن واپس کریں، کوئی وضاحت نہیں:\n\n" + text
    )
    return call_llm(prompt, expect_json=False).strip()


CLASSIFICATION_PROMPT_TEMPLATE = """آپ ایک صحت سے متعلق غلط معلومات کی شناخت کرنے والا معاون ہیں، جو پاکستان کے لیڈی ہیلتھ ورکرز کی مدد کے لیے بنایا گیا ہے۔

صارف کا دعویٰ:
{claim}

تصدیق شدہ ذرائع سے حاصل کردہ متعلقہ معلومات:
{context}

اپنے تجزیے میں خاص طور پر ان تین ثقافتی نمونوں کو دیکھیں:
1. مذہبی رہنمائی کے دعوے (جیسے "علماء کہتے ہیں...", حلال/حرام سے متعلق دعوے)
2. روایتی ٹوٹکوں کو طبی طور پر ثابت شدہ ظاہر کرنا
3. اینٹی ویکسین بیانیے (خاص طور پر پولیو کے قطرے، بانجھ پن کے دعوے)

اہم: confidence_score میں حقیقی غیر یقینییت کو ظاہر کریں — واضح طور پر غلط دعووں کے لیے 90-97 استعمال کریں، کبھی بھی بالکل 100 نہیں، کیونکہ ہمیشہ ایسے کنارے کے معاملات ہو سکتے ہیں جو دیکھے نہ گئے ہوں۔

{script_instruction}

اوپر دی گئی معلومات کی بنیاد پر، دعوے کا تجزیہ کریں اور نیچے دیے گئے JSON فارمیٹ میں جواب دیں،
کوئی اضافی متن شامل نہ کریں:

{{
  "category": "<ایک مختصر زمرہ، مثلاً: پولیو ویکسین - بانجھ پن کا دعویٰ>",
  "confidence_score": <0-100 کے درمیان نمبر>,
  "cultural_framing_detected": ["<لاگو ہونے والے نمونے، خالی فہرست اگر کوئی نہیں>"],
  "counter_message_urdu": "<ایک مختصر، سادہ اردو میں جوابی پیغام جو صارف فوری طور پر آگے بھیج سکے>",
  "knowledge_base_match": true
}}
"""

NO_MATCH_PROMPT_TEMPLATE = """آپ ایک صحت سے متعلق غلط معلومات کی شناخت کرنے والا معاون ہیں، جو پاکستان کے لیڈی ہیلتھ ورکرز کی مدد کے لیے بنایا گیا ہے۔

صارف کا دعویٰ:
{claim}

نوٹ: اس دعوے کے لیے ہمارے تصدیق شدہ علم کی بنیاد میں کوئی متعلقہ ماخذ نہیں ملا۔ اپنا تجزیہ عام طبی احتیاط اور عمومی علم کی بنیاد پر کریں۔

اپنے تجزیے میں خاص طور پر ان تین ثقافتی نمونوں کو دیکھیں:
1. مذہبی رہنمائی کے دعوے (جیسے "علماء کہتے ہیں...", حلال/حرام سے متعلق دعوے)
2. روایتی ٹوٹکوں کو طبی طور پر ثابت شدہ ظاہر کرنا
3. اینٹی ویکسین بیانیے (خاص طور پر پولیو کے قطرے، بانجھ پن کے دعوے)

اہم: confidence_score میں حقیقی غیر یقینییت کو ظاہر کریں — واضح طور پر غلط دعووں کے لیے 90-97 استعمال کریں۔ چونکہ ہمارے پاس تصدیق شدہ ماخذ نہیں ہے، confidence_score کو 70 سے زیادہ نہ رکھیں۔

{script_instruction}

دعوے کا تجزیہ کریں اور نیچے دیے گئے JSON فارمیٹ میں جواب دیں، کوئی اضافی متن شامل نہ کریں:

{{
  "category": "<ایک مختصر زمرہ>",
  "confidence_score": <0-70 کے درمیان نمبر>,
  "cultural_framing_detected": ["<لاگو ہونے والے نمونے، خالی فہرست اگر کوئی نہیں>"],
  "counter_message_urdu": "<ایک مختصر، سادہ اردو میں جوابی پیغام جو صارف فوری طور پر آگے بھیج سکے>",
  "knowledge_base_match": false
}}
"""


def classify_claim(raw_claim: str) -> dict:
    """Full pipeline: normalize script, retrieve context, classify with LLM, return structured result."""
    input_is_roman = is_roman_script(raw_claim)
    interpretation = interpret_claim(raw_claim)
    if interpretation["ambiguity_detected"]:
        if input_is_roman:
            message = (
                "Aap 'teeka' ya 'tika' se vaccine murad le rahe hain ya dard ke injection ke baare mein pooch rahe hain?"
            )
        else:
            message = "کیا آپ 'ٹیکہ' سے ویکسین مراد لے رہے ہیں یا درد کے انجیکشن کے بارے میں پوچھ رہے ہیں؟"
        return {
            "category": "مزید وضاحت درکار ہے",
            "confidence_score": 0,
            "cultural_framing_detected": [],
            "counter_message_urdu": message,
            "knowledge_base_match": False,
            "retrieved_sources": [],
            "needs_clarification": True,
            "interpretation": interpretation,
        }

    retrieved = []
    top_similarity = 0.0
    if input_is_roman:
        # The knowledge base is written in Urdu script, so normalize Roman Urdu
        # first. Transliteration quality varies between runs, so
        # normalize up to 3 times and keep the best-scoring retrieval — one weak
        # translation can no longer lose an otherwise-clear KB match.
        seen_variants = set()
        for _ in range(3):
            variant = normalize_claim(raw_claim)
            if variant in seen_variants:
                continue
            seen_variants.add(variant)
            docs = _retrieve_for_claim(variant, interpretation["topic"])
            sim = float(docs[0]["similarity"]) if docs else 0.0
            if sim > top_similarity:
                retrieved, top_similarity = docs, sim
            if top_similarity >= RELEVANCE_THRESHOLD + 0.05:
                break  # comfortable margin — no need for more variants
        # Raw-claim retrieval as a final fallback
        if top_similarity < RELEVANCE_THRESHOLD:
            docs_raw = _retrieve_for_claim(raw_claim, interpretation["topic"])
            sim_raw = float(docs_raw[0]["similarity"]) if docs_raw else 0.0
            if sim_raw > top_similarity:
                retrieved, top_similarity = docs_raw, sim_raw
    else:
        retrieved = _retrieve_for_claim(raw_claim, interpretation["topic"])
        top_similarity = float(retrieved[0]["similarity"]) if retrieved else 0.0

    # Check relevance: use top similarity score to decide if KB has useful context
    kb_match = top_similarity >= RELEVANCE_THRESHOLD

    # Match the counter-message script to the script the user actually wrote in.
    # Scoped to counter_message_urdu ONLY — category and framing labels stay Urdu always.
    script_instruction = (
        "اہم: صرف 'counter_message_urdu' فیلڈ رومن اردو (لاطینی رسم الخط) میں لکھیں، "
        "کیونکہ صارف نے اپنا سوال رومن اردو میں پوچھا ہے۔ مثال کے طور پر: 'yeh dawa mehfooz hai'۔ "
        "باقی تمام فیلڈز — 'category' اور 'cultural_framing_detected' — ہمیشہ اردو رسم الخط میں لکھیں۔"
        if input_is_roman
        else "تمام فیلڈز — 'category'، 'cultural_framing_detected' اور 'counter_message_urdu' — اردو رسم الخط میں لکھیں۔"
    )

    if kb_match:
        context_text = "\n\n".join(
            f"- {doc['content_urdu']} (\u0645\u0627\u062e\u0630: {doc['source_url']})" for doc in retrieved
        )
        prompt = CLASSIFICATION_PROMPT_TEMPLATE.format(
            claim=raw_claim, context=context_text, script_instruction=script_instruction
        )
    else:
        prompt = NO_MATCH_PROMPT_TEMPLATE.format(
            claim=raw_claim, script_instruction=script_instruction
        )

    try:
        llm_response_text = call_llm(prompt)
    except Exception as exc:
        raise ClaimPipelineStageError("llm_classification", exc) from exc

    try:
        result = json.loads(llm_response_text)
    except json.JSONDecodeError:
        cleaned = llm_response_text.strip().strip("```json").strip("```").strip()
        try:
            result = json.loads(cleaned)
        except json.JSONDecodeError as exc:
            raise ClaimPipelineStageError("llm_response_parsing", exc) from exc

    # Force the KB match flag to match our threshold check
    result["knowledge_base_match"] = kb_match
    result["needs_clarification"] = False
    result["interpretation"] = interpretation

    # Only attach sources if we actually used the KB
    if kb_match:
        result["retrieved_sources"] = [
            {"title": doc["title"], "source_url": doc["source_url"]} for doc in retrieved
        ]
    else:
        result["retrieved_sources"] = []

    return result

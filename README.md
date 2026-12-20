
# Health-Guard-Urdu

**HealthGuard Urdu** is an AI-powered health-misinformation detection system for Urdu-language content in Pakistan. It takes a user-submitted health claim as **text**, retrieves matching entries from a vetted knowledge base, and returns a short, plain-Urdu counter-message as **text plus synthesized audio**.

Developed as a submission for the **2026 IEEE Technology Summit AI Founder Showcase** (Ideation track, Budapest, October 1–2, 2026) and adapted for the **Bano Qabil AI Hackathon Pakistan 2026**, hosted by Alkhidmat Foundation.

## Project Status

**Prototype implementation; deployment requires setup.** The API supports pgvector retrieval through a separate private embedding service. For a safe rollout, it defaults to the existing token-overlap retrieval until `RETRIEVAL_BACKEND=pgvector` is set after the service and database function are ready. Production Render and Supabase state has not been verified from this repository workspace.

- **Knowledge-base retrieval** — the rollout default ranks entries by token overlap; when configured for pgvector, the API embeds claims with the same multilingual MiniLM model used to index the 12-document Urdu knowledge base
- **Roman Urdu support** — LLM-based script normalization tries up to three Urdu-script variants and keeps the best vector match
- **Script-aware output** — the counter-message comes back in the script the user wrote in (Roman Urdu in → Roman Urdu out), with a one-click toggle to switch scripts
- **Verified sources** — KB hits link to their primary source with clickable `[verify]` links where one exists; one document is intentionally left without a specific citation, disclosed in `kb_sourcing_methodology.md`
- **Urdu TTS** — audio counter-message via gTTS, playable inline in the demo page

## The Problem

Health misinformation spreads rapidly through Urdu-language social media — particularly WhatsApp, where forwarding is the default behavior. Most fact-checking tools target English content, leaving Urdu speakers with no quick way to verify the remedies, warnings, and "cures" that reach them daily. HealthGuard Urdu closes that gap: paste the claim, get a verdict and an audio reply you can forward right back.

The primary audience is organizations running vaccination campaigns, maternal and
child-health programs, community health-worker services, rural health
initiatives, public-health departments, immunization hotlines, and health
education programs. The system is designed for Lady Health Workers and similar
field staff who need safe, shareable Urdu responses.

## How It Works

1. **Input** — user submits a health claim as text: Urdu script or Roman Urdu (the script is auto-detected).
2. **Normalization** — Roman Urdu / English claims are transliterated into standard Urdu script before retrieval. Retrieval tries up to three transliteration variants and keeps the best match.
3. **Retrieval** — the safe rollout default ranks knowledge-base entries by token overlap. After the private embedding service and SQL function are ready, set `RETRIEVAL_BACKEND=pgvector`; the API then encodes claims with `paraphrase-multilingual-MiniLM-L12-v2` and calls Supabase's `match_healthguard_kb` function for cosine-similarity search.
4. **Classification** — the retrieved context plus the claim go to Qwen through Alibaba Model Studio, which returns a category, confidence score, detected cultural framing patterns (religious authority, traditional-remedy, anti-vaccine), and a short counter-message — in the script the user wrote in.
5. **Speech** — the counter-message is converted to Urdu audio via gTTS (Google Text-to-Speech).
6. **Response** — the API returns the classification and counter-message text; it includes playable audio when speech generation succeeds.

Roman Urdu terms with multiple health meanings, such as `tika`, `teeka`,
`tikka`, `teekay`, and `قطرے`, are checked against a domain lexicon before
retrieval. When the context does not disambiguate vaccine versus injection,
the system returns `needs_clarification` instead of a confident classification.
The knowledge base supports separate vaccine, injection, maternal-health, and
child-health categories so those meanings can be expanded independently.

With pgvector enabled, if no retrieved document clears the provisional 0.55 cosine-similarity threshold, the system says so honestly (`KB match: No`, capped confidence, no fabricated sources) and answers from general medical caution. The threshold still needs calibration against a labeled retrieval test set.

### Scope of this build

Text-in, **text + audio-out**. No image OCR, no ASR (speech-to-text), and no WhatsApp/Telegram bot integration in this build.

## Known Limitations

- Confidence scores are LLM-generated and prompt-guided (capped below 100 for non-absolute claims), not independently calibrated against a labeled test set
- The displayed confidence is a model estimate, not a validated probability; the result page says so.
- The 0.55 vector relevance threshold is provisional and has not been calibrated against a labeled retrieval test set.
- The API defaults to token-overlap retrieval for deployment safety. Enable pgvector only after applying `supabase/match_function.sql`, deploying the private embedding service, and configuring its URL and token.
- 2 of 12 KB documents cite general public-health consensus rather than a single linkable primary source (disclosed per-document in `kb_sourcing_methodology.md`)
- Unit tests cover ambiguity handling, vector RPC wiring, and audio-failure behavior. The live Supabase function, private embedding service, and complete production pipeline have not been independently verified from this workspace.
- The prototype is privacy-minimized, not a zero-storage or compliance-certified service. When configured, claim text is sent to the private embedding service and Alibaba Model Studio; generated speech is sent to gTTS. Review provider and hosting retention terms before organizational deployment.
- Submitted claims are not intentionally written to the Supabase knowledge-base table. Application logs contain only sanitized failure categories and request IDs, but Render and other infrastructure may retain technical request metadata under their own policies
- Generated MP3 audio is retained only in process memory for up to 10 minutes or 100 items and is not written to the repository or service filesystem; it is lost when the process restarts
- If audio generation fails, the API still returns the classification and text result and marks audio as unavailable
- The demo limits claim and transliteration inputs to 2,000 characters and applies an in-memory per-client rate limit of 30 requests per 10 minutes

## Privacy and Organizational Use

Do not submit names, CNIC numbers, phone numbers, addresses, patient identifiers,
medical records, or other confidential information. The application does not
intentionally persist submitted claim text in its Supabase knowledge-base table
and does not provide user history. It does not guarantee that external providers
or hosting infrastructure retain no data.

When configured, the application sends claim-related text to the private
embedding service and Alibaba Model Studio for normalization/classification,
and to gTTS for Urdu speech. Before allowing staff to use real organizational
data, the organization should review provider terms, hosting logs,
retention/deletion requirements, access controls and applicable
privacy obligations. The intended use is public, non-identifying health-claim
checking under human review.

An optional `GET /admin/summary` endpoint exposes only process-local aggregate
counters (classifications, clarification requests, knowledge-base matches,
misses and failures). It is disabled unless `SUMMARY_TOKEN` is configured and
the caller sends it as the `X-Summary-Token` header. The counters contain no
claim text, reset when the process restarts, and are not a substitute for an
approved analytics or audit system.

## Roadmap

- **WhatsApp delivery** — the pipeline is already text-in / text+audio-out, matching WhatsApp's interface exactly; a bot front-end puts counter-messages directly into the channel where the misinformation travels
- **Voice-note input (ASR)** — many WhatsApp health claims arrive as voice notes, not text; speech-to-text extends coverage to that format
- **Knowledge-base scale-up** — grow beyond 12 prototype documents, add named primary sources, and calibrate the vector relevance threshold against reviewed claims

## Tech Stack

| Layer | Technology |
| --- | --- |
| API | FastAPI + Uvicorn |
| Knowledge base and retrieval | Supabase Postgres; token overlap by default, optional pgvector cosine search |
| Query and document embeddings | sentence-transformers (`paraphrase-multilingual-MiniLM-L12-v2`, 384-dim) in a private embedding service and the indexing script |
| LLM classification | Qwen via Alibaba Model Studio (Singapore workspace) |
| TTS | gTTS (Google Text-to-Speech, Urdu — no API key needed) |

## API Endpoints

| Method | Path | Description | Status |
| --- | --- | --- | --- |
| GET | `/` | Browser demo form (no API client needed) | Implemented |
| GET | `/health` | Liveness check | Implemented |
| POST | `/check-claim` | HTML for browser forms; JSON when requested with `Accept: application/json` | Implemented |
| POST | `/transliterate` | On-demand conversion between Roman Urdu and Urdu script | Implemented |
| GET | `/audio/{filename}` | Serve a generated MP3 counter-message | Implemented |

## Getting Started

### Prerequisites

- Python 3.10+
- A Supabase project (URL + service-role key)
- An Alibaba Model Studio API key with access to the Singapore workspace
- No TTS credentials needed (gTTS is free and keyless)

### Setup

```bash
git clone https://github.com/AliHasnainAbro/Health-Guard-Urdu.git
cd Health-Guard-Urdu

python -m venv .venv
# Windows
.venv\Scripts\activate
# macOS / Linux
source .venv/bin/activate

pip install -r requirements.txt
pip install -r services/embedding/requirements.txt

cp .env.example .env   # then fill in SUPABASE_URL, SUPABASE_SERVICE_KEY, and LLM_API_KEY
```

### Knowledge base setup (one-time)

1. In the Supabase dashboard SQL editor, run `supabase/schema.sql` (creates the `healthguard_kb` table and pgvector index with RLS and least-privilege grants).
2. Run `supabase/match_function.sql` to create or update the vector-search function.
3. Run `supabase/security_hardening.sql` to reapply least-privilege table and RPC grants and remove public execution from any `rls_auto_enable()` function.
4. Embed and load the knowledge base:

```bash
python scripts/index_kb.py   # safe to re-run; clears rows before inserting
```

The indexing script and query service share their model name and vector dimension in `app/embedding_config.py`. Re-index the knowledge base whenever the embedding model changes.

### Run

```bash
# Terminal 1: the private model service
uvicorn services.embedding.main:app --port 9000

# Terminal 2: the API
uvicorn app.main:app --reload
```

The API defaults to token-overlap retrieval. To enable pgvector, configure
`RETRIEVAL_BACKEND=pgvector`, `EMBEDDING_API_URL`, and `EMBEDDING_API_TOKEN`
after the SQL function and private embedding service are ready.

Interactive API docs (Swagger UI) are then available at `http://127.0.0.1:8000/docs`, and the browser demo at `http://127.0.0.1:8000/`.

### Render deployment

Create the API Render Web Service from this repository using the included
[Render configuration](./render.yaml). Set these environment variables in the
Render dashboard:

`SUPABASE_URL`, `SUPABASE_SERVICE_KEY`, `LLM_API_KEY`, `LLM_BASE_URL`,
`LLM_MODEL`, `LLM_FALLBACK_MODEL`, `EMBEDDING_API_URL`,
`EMBEDDING_API_TOKEN`, and `FRONTEND_ORIGINS`. Set
`RETRIEVAL_BACKEND=pgvector` only after the private embedding service and SQL
function are ready; otherwise the API retains token-overlap retrieval. The working LLM
settings are:

```text
LLM_BASE_URL=https://ws-de23fer3gmw7ckpd.ap-southeast-1.maas.aliyuncs.com/compatible-mode/v1
LLM_MODEL=qwen3.7-max-2026-06-08
LLM_FALLBACK_MODEL=qwen3.6-plus
```

After deployment, the browser demo is available at the Render service URL and
the API documentation is available at `/docs`.

The Render configuration targets Alibaba Model Studio's Singapore workspace
endpoint. The configured primary model is `qwen3.7-max-2026-06-08` and the
fallback is `qwen3.6-plus`; both must be enabled for the workspace and available
quota. Keep the API key only in Render environment variables.

### Private embedding service

The API service stays lightweight. Deploy `services/embedding` as a separate
**private** service in the same Render region and workspace; do not expose its
`/embed` endpoint publicly. Use these commands:

```text
Build: pip install -r services/embedding/requirements.txt
Start: uvicorn services.embedding.main:app --host 0.0.0.0 --port 10000
```

Choose an instance with enough memory to load MiniLM (at least 2 GB is
recommended; this may require a paid plan). Set `EMBEDDING_API_TOKEN` to the same long random secret on both services. On the API service, set
`EMBEDDING_API_URL` to the private service URL ending in `/embed`, for example
`http://healthguard-embedding:10000/embed` when that is the internal hostname.
Never use a public URL for this service. After confirming the SQL function and
embedding service are available, set `RETRIEVAL_BACKEND=pgvector` on the API
service to activate vector retrieval.

For local development, run `uvicorn services.embedding.main:app --port 9000`
in one terminal. Set `RETRIEVAL_BACKEND=pgvector`,
`EMBEDDING_API_URL=http://127.0.0.1:9000/embed`, and the same
`EMBEDDING_API_TOKEN` in `.env` before starting the API.

The API service uses `runtime.txt` and `PYTHON_VERSION` to pin Render to Python
3.11.9. It stays free of Torch and the embedding model to fit its 512 MiB
instance. The separate embedding service pins CPU-only PyTorch and needs its
own adequately sized instance. If the
service was created manually in the Render dashboard, add
`PYTHON_VERSION=3.11.9` under **Environment Variables** too; changing
`render.yaml` alone does not update an existing dashboard-created service.

Never expose `SUPABASE_SERVICE_KEY` or `LLM_API_KEY` in a public frontend.
Keep all backend settings in Render.

## Project Structure

```
Health-Guard-Urdu/
├── app/
│   ├── main.py          # FastAPI app: demo form, /check-claim, /transliterate, /audio
│   ├── rag.py           # RAG pipeline: normalization, retrieval, classification
│   ├── embedding_config.py # Shared embedding model and vector dimensions
│   ├── privacy.py       # input limits, request IDs and in-memory rate limiting
│   └── tts.py           # in-memory gTTS Urdu text-to-speech cache
├── services/
│   └── embedding/       # Private MiniLM query-embedding service
├── data/
│   ├── kb_documents.json           # 12-doc Urdu knowledge base
│   └── kb_sourcing_methodology.md  # source provenance audit trail
├── scripts/
│   └── index_kb.py      # embed + load KB into Supabase (re-runnable)
├── supabase/
│   ├── schema.sql       # healthguard_kb table, RLS/grants + pgvector index
│   ├── match_function.sql  # similarity-search function
│   └── security_hardening.sql # least-privilege grants for existing projects
├── .env.example
├── requirements.txt
├── LICENSE
└── README.md
```

## License

Released under the [MIT License](LICENSE) — Copyright (c) 2026 Ali Hasnain Abro.

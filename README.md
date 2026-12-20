
# Health-Guard-Urdu

**HealthGuard Urdu** is an AI-powered health-misinformation detection system for Urdu-language content in Pakistan. It takes a user-submitted health claim as **text**, retrieves matching entries from a vetted knowledge base, and returns a short, plain-Urdu counter-message as **text plus synthesized audio**.

Developed as a submission for the **2026 IEEE Technology Summit AI Founder Showcase** (Ideation track, Budapest, October 1–2, 2026) and adapted for the **Bano Qabil AI Hackathon Pakistan 2026**, hosted by Alkhidmat Foundation.

## Project Status

**Working prototype.** The pipeline accepts Urdu/Roman Urdu claims and returns a classification and text counter-message, with audio when speech generation succeeds. A browser demo form is served at `/` for trying it without any API client.

- **Knowledge-base retrieval** — the live API ranks entries from a 12-document Urdu knowledge base in Supabase using token overlap and a per-document threshold
- **Roman Urdu support** — LLM-based script normalization tries up to three Urdu-script variants and keeps the best token-overlap match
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
2. **Normalization** — Roman Urdu / English claims are transliterated into standard Urdu script before retrieval, because token overlap across scripts is low. Retrieval tries up to three transliteration variants and keeps the best match.
3. **Retrieval** — the API ranks knowledge-base entries by the share of claim tokens found in each entry's title, category, and Urdu content. It only uses entries scoring at least 0.45.
4. **Classification** — the retrieved context plus the claim go to Qwen through Alibaba Model Studio, which returns a category, confidence score, detected cultural framing patterns (religious authority, traditional-remedy, anti-vaccine), and a short counter-message — in the script the user wrote in.
5. **Speech** — the counter-message is converted to Urdu audio via gTTS (Google Text-to-Speech).
6. **Response** — the API returns the classification and counter-message text; it includes playable audio when speech generation succeeds.

Roman Urdu terms with multiple health meanings, such as `tika`, `teeka`,
`tikka`, `teekay`, and `قطرے`, are checked against a domain lexicon before
retrieval. When the context does not disambiguate vaccine versus injection,
the system returns `needs_clarification` instead of a confident classification.
The knowledge base supports separate vaccine, injection, maternal-health, and
child-health categories so those meanings can be expanded independently.

If nothing in the knowledge base clears the token-overlap threshold, the system says so honestly (`KB match: No`, capped confidence, no fabricated sources) and answers from general medical caution.

### Scope of this build

Text-in, **text + audio-out**. No image OCR, no ASR (speech-to-text), and no WhatsApp/Telegram bot integration in this build.

## Known Limitations

- Confidence scores are LLM-generated and prompt-guided (capped below 100 for non-absolute claims), not independently calibrated against a labeled test set
- The displayed confidence is a model estimate, not a validated probability; the result page says so.
- Live retrieval uses token overlap, not vector similarity. It may miss relevant paraphrases, especially when they share few words with a knowledge-base entry.
- 2 of 12 KB documents cite general public-health consensus rather than a single linkable primary source (disclosed per-document in `kb_sourcing_methodology.md`)
- Tested against single-claim inputs across all 3 categories, adversarial prompt injection, and Roman Urdu variants; not stress-tested at scale or against compound/ambiguous real-world WhatsApp forwards
- The prototype is privacy-minimized, not a zero-storage or compliance-certified service. Claims are sent to Alibaba Model Studio for processing and generated speech is sent to gTTS; provider retention and training-use terms must be reviewed before organizational deployment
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

The current deployment sends claim-related text to Alibaba Model Studio for
normalization/classification and to gTTS for Urdu speech. Before allowing staff
to use real organizational data, the organization should review provider terms,
hosting logs, retention/deletion requirements, access controls and applicable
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
- **Knowledge-base scale-up** — grow beyond 12 prototype documents, add named primary sources, and re-evaluate the 0.45 token-overlap threshold

## Tech Stack

| Layer | Technology |
| --- | --- |
| API | FastAPI + Uvicorn |
| Knowledge base and live retrieval | Supabase Postgres; token-overlap ranking in the API |
| Offline indexing | sentence-transformers (`paraphrase-multilingual-MiniLM-L12-v2`, 384-dim) creates stored embeddings |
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

cp .env.example .env   # then fill in SUPABASE_URL, SUPABASE_SERVICE_KEY, and LLM_API_KEY
```

### Knowledge base setup (one-time)

1. In the Supabase dashboard SQL editor, run `supabase/schema.sql` (creates the `healthguard_kb` table and pgvector index).
2. Embed and load the knowledge base:

```bash
python scripts/index_kb.py   # safe to re-run; clears rows before inserting
```

The indexing script stores embeddings, but the live API currently does not use them. It ranks the stored documents with token overlap instead. `supabase/match_function.sql` defines a vector-search function, but the API does not call it.

### Run

```bash
uvicorn app.main:app --reload
```

Interactive API docs (Swagger UI) are then available at `http://127.0.0.1:8000/docs`, and the browser demo at `http://127.0.0.1:8000/`.

### Free deployment with Render

Create a free Render Web Service from this repository using the included
[Render configuration](./render.yaml). Set these environment variables in the
Render dashboard:

`SUPABASE_URL`, `SUPABASE_SERVICE_KEY`, `LLM_API_KEY`, `LLM_BASE_URL`,
`LLM_MODEL`, `LLM_FALLBACK_MODEL`, and `FRONTEND_ORIGINS`. The working LLM
settings are:

```text
LLM_BASE_URL=https://ws-de23fer3gmw7ckpd.ap-southeast-1.maas.aliyuncs.com/compatible-mode/v1
LLM_MODEL=qwen3.7-max-2026-06-08
LLM_FALLBACK_MODEL=qwen3.6-plus
```

After deployment, the browser demo is available at the Render service URL and
the API documentation is available at `/docs`.

The current production deployment uses Alibaba Model Studio's Singapore
workspace endpoint. The primary model is `qwen3.7-max-2026-06-08` and the
fallback is `qwen3.6-plus`; both must be enabled for the workspace and free
quota. Keep the API key only in Render environment variables.

The repository includes `runtime.txt` and a `PYTHON_VERSION` setting to pin
Render to Python 3.11.9. It also pins the CPU-only PyTorch wheel because the
free Render instance has 512 MiB of memory and cannot start with the
CUDA-enabled PyTorch packages. These settings avoid dependency builds from
source and out-of-memory startup failures. If the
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
│   ├── privacy.py       # input limits, request IDs and in-memory rate limiting
│   └── tts.py           # in-memory gTTS Urdu text-to-speech cache
├── data/
│   ├── kb_documents.json           # 12-doc Urdu knowledge base
│   └── kb_sourcing_methodology.md  # source provenance audit trail
├── scripts/
│   └── index_kb.py      # embed + load KB into Supabase (re-runnable)
├── supabase/
│   ├── schema.sql       # healthguard_kb table + pgvector index
│   └── match_function.sql  # similarity-search function
├── .env.example
├── requirements.txt
├── LICENSE
└── README.md
```

## License

Released under the [MIT License](LICENSE) — Copyright (c) 2026 Ali Hasnain Abro.

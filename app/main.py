"""
HealthGuard Urdu — FastAPI backend.

Scope (per project spec): text-in, text+audio-out. No image OCR, no ASR,
no WhatsApp/Telegram bot integration in this build.
"""

import os
import logging
from html import escape

import requests
from fastapi import FastAPI, Form, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse, JSONResponse, Response

from app.privacy import (
    MAX_CLAIM_LENGTH,
    MAX_TRANSLITERATION_LENGTH,
    allow_request,
    get_summary,
    new_request_id,
    record_classification,
    record_failure,
    summary_token_matches,
)
from app.rag import (
    ClaimPipelineStageError,
    call_llm,
    classify_claim,
    is_roman_script,
    to_urdu_script,
)
from app.tts import get_audio as get_cached_audio
from app.tts import text_to_speech_urdu

logger = logging.getLogger(__name__)

app = FastAPI(
    title="HealthGuard Urdu",
    description="Urdu health-misinformation classification via RAG, with Urdu TTS counter-message output.",
    version="0.1.0",
)

frontend_origins = [
    origin.strip()
    for origin in os.environ.get("FRONTEND_ORIGINS", "").split(",")
    if origin.strip()
]
if frontend_origins:
    app.add_middleware(
        CORSMiddleware,
        allow_origins=frontend_origins,
        allow_credentials=False,
        allow_methods=["GET", "POST"],
        allow_headers=["Accept", "Content-Type"],
    )


@app.get("/health")
def health_check():
    """Basic liveness check — confirms the API is running."""
    return {"status": "ok", "service": "healthguard-urdu"}


@app.get("/", response_class=HTMLResponse)
def demo_form():
    """Minimal HTML form for browser-based testing without Postman."""
    return """
    <html><body style="font-family: sans-serif; max-width: 600px; margin: 40px auto;">
      <h2>HealthGuard Urdu — Demo</h2>
      <p style="background:#fff3cd;padding:10px;border:1px solid #e0c36b;">
        Privacy notice: Do not enter names, CNIC numbers, phone numbers, addresses,
        patient identifiers, medical records, or other sensitive information.
        Submitted text is processed by external language and speech providers.
      </p>
      <form action="/check-claim" method="post">
        <textarea name="claim" rows="4" style="width:100%;" dir="rtl"
          placeholder="\u06cc\u06c1\u0627\u06ba \u062f\u0639\u0648\u06cc\u0670 \u0644\u06a9\u06be\u06cc\u06ba..."></textarea><br><br>
        <button type="submit">Check Claim</button>
      </form>
    </body></html>
    """


@app.post("/check-claim")
def check_claim(request: Request, claim: str = Form(..., max_length=MAX_CLAIM_LENGTH)):
    """Classify a claim without intentionally persisting its text."""
    request_id = new_request_id()
    client_id = request.client.host if request.client else "unknown"
    if not allow_request(client_id):
        raise HTTPException(
            status_code=429,
            detail="Too many requests. Please try again later.",
            headers={"Retry-After": "600", "X-Request-ID": request_id},
        )
    try:
        result = classify_claim(claim)
    except Exception as exc:
        record_failure("classification_failures")
        cause = exc.cause if isinstance(exc, ClaimPipelineStageError) else exc
        response = getattr(cause, "response", None)
        provider_status = getattr(response, "status_code", None)
        error_code = getattr(cause, "code", None)
        logger.error(
            "Claim classification failed request_id=%s stage=%s exception_type=%s "
            "provider_status=%s error_code=%s",
            request_id,
            exc.stage if isinstance(exc, ClaimPipelineStageError) else "unknown",
            type(cause).__name__,
            provider_status,
            error_code,
        )
        raise HTTPException(
            status_code=502,
            detail="Claim classification failed. Please try again later.",
            headers={"X-Request-ID": request_id},
        )

    # TTS needs actual Urdu script regardless of what script is displayed on screen —
    # gTTS with lang='ur' mispronounces Roman-script (Latin-letter) input badly.
    tts_text = result["counter_message_urdu"]
    if is_roman_script(tts_text):
        try:
            tts_text = to_urdu_script(tts_text)
        except requests.RequestException:
            tts_text = result["counter_message_urdu"]

    audio_file = None
    try:
        audio_file = text_to_speech_urdu(tts_text)
    except Exception:
        record_failure("audio_failures")
        logger.error(
            "Audio generation failed request_id=%s error_type=audio_generation_failure",
            request_id,
        )
    record_classification(result)

    framing = result.get("cultural_framing_detected", [])
    sources = result.get("retrieved_sources", [])
    kb_match = result.get("knowledge_base_match", False)
    needs_clarification = result.get("needs_clarification", False)
    if "application/json" in request.headers.get("accept", "").lower():
        return JSONResponse(
            content={
                "category": result.get("category", ""),
                "confidence_score": result.get("confidence_score"),
                "counter_message": result.get("counter_message_urdu", ""),
                "knowledge_base_match": kb_match,
                "needs_clarification": needs_clarification,
                "cultural_framing_detected": framing,
                "retrieved_sources": sources,
                "audio_url": f"/audio/{audio_file}" if audio_file else None,
            },
            headers={"X-Request-ID": request_id},
        )

    # Convert button initial state: offer the script the counter-message is NOT in
    if is_roman_script(claim):
        convert_target, convert_label = "urdu", "🔤 اردو رسم الخط میں دیکھیں"
    else:
        convert_target, convert_label = "roman", "🔤 Roman Urdu میں دیکھیں"

    # Build HTML result page with embedded audio player
    framing_html = "<br>".join(f"&bull; {f}" for f in framing) if framing else "<em>None detected</em>"

    # Parse source_url format: "citation text ||| url1; url2" -> citation + clickable links
    def source_line(s):
        raw = s.get("source_url", "")
        title = s["title"]
        if " ||| " in raw:
            citation, urls_part = raw.split(" ||| ", 1)
            urls = [u.strip() for u in urls_part.split(";") if u.strip()]
            links = " ".join(
                f'<a href="{u}" target="_blank" style="font-size:0.85em">[verify]</a>'
                for u in urls
            )
            return f"&bull; <strong>{title}</strong><br><small>{citation} {links}</small>"
        elif raw.startswith("http"):
            return f'&bull; <a href="{raw}" target="_blank">{title}</a>'
        else:
            return f"&bull; {title} <small>({raw})</small>"

    if kb_match and sources:
        sources_html = "<br>".join(source_line(s) for s in sources)
    else:
        sources_html = "<em>Not found in verified knowledge base &mdash; answer based on general medical caution.</em>"

    return HTMLResponse(content=f"""
    <html><body style="font-family: sans-serif; max-width: 600px; margin: 40px auto;" dir="rtl">
      <h2>HealthGuard Urdu &mdash; Result</h2>
      <p><strong>Claim:</strong> {escape(claim)}</p>
      <p><strong>Category:</strong> {escape(str(result['category']))}</p>
      <p><strong>Model confidence estimate:</strong> {result['confidence_score']}%
        <small>(not an independently validated probability)</small></p>
      <p><strong>KB match:</strong> {"Yes" if kb_match else "No"}</p>
      <p><strong>Important:</strong> This prototype provides general information, not a diagnosis or medical advice.</p>
      {"<p><strong>Safety notice:</strong> This claim needs clarification before it can be classified.</p>" if needs_clarification else ""}
      <p><strong>Cultural framing:</strong><br>{framing_html}</p>
      <p><strong>Counter-message:</strong><br>
        <span id="counter-message">{escape(str(result['counter_message_urdu']))}</span><br>
        <button onclick="convertScript()" id="convert-btn" data-target="{convert_target}"
          style="margin-top:6px;">{convert_label}</button>
      </p>
      <p><strong>Listen:</strong><br>
        {f'<audio controls src="/audio/{audio_file}" style="width:100%; direction:ltr;">Your browser does not support audio.</audio>' if audio_file else '<em>Audio is temporarily unavailable. The text result is shown above.</em>'}
      </p>
      <p><strong>Sources:</strong><br>{sources_html}</p>
      <hr>
      <a href="/">&larr; Check another claim</a>
      <script>
      async function convertScript() {{
        const msgEl = document.getElementById('counter-message');
        const btn = document.getElementById('convert-btn');
        const currentTarget = btn.dataset.target || 'urdu';
        btn.disabled = true;
        try {{
          const resp = await fetch('/transliterate', {{
            method: 'POST',
            headers: {{'Content-Type': 'application/x-www-form-urlencoded'}},
            body: `text=${{encodeURIComponent(msgEl.textContent)}}&target=${{currentTarget}}`
          }});
          const data = await resp.json();
          msgEl.textContent = data.converted;
          btn.dataset.target = currentTarget === 'urdu' ? 'roman' : 'urdu';
          btn.textContent = currentTarget === 'urdu' ? '🔤 Roman Urdu میں دیکھیں' : '🔤 اردو رسم الخط میں دیکھیں';
        }} finally {{
          btn.disabled = false;
        }}
      }}
      </script>
    </body></html>
    """)


@app.get("/admin/summary")
def admin_summary(request: Request):
    """Return optional aggregate metrics without exposing submitted content."""
    if not summary_token_matches(request.headers.get("X-Summary-Token")):
        raise HTTPException(status_code=404, detail="Not found")
    return get_summary()


@app.post("/transliterate")
def transliterate(
    request: Request,
    text: str = Form(..., max_length=MAX_TRANSLITERATION_LENGTH),
    target: str = Form(...),
):
    """Convert text between Roman Urdu and Urdu script on demand."""
    request_id = new_request_id()
    client_id = request.client.host if request.client else "unknown"
    if not allow_request(client_id):
        raise HTTPException(
            status_code=429,
            detail="Too many requests. Please try again later.",
            headers={"Retry-After": "600", "X-Request-ID": request_id},
        )
    if target == "urdu":
        try:
            converted = to_urdu_script(text)
        except Exception:
            raise HTTPException(
                status_code=502,
                detail="Text conversion failed. Please try again later.",
                headers={"X-Request-ID": request_id},
            )
    else:
        prompt = (
            "درج ذیل متن کو رومن اردو میں تبدیل کریں۔ "
            "صرف تبدیل شدہ متن واپس کریں، کوئی وضاحت نہیں:\n\n" + text
        )
        try:
            converted = call_llm(prompt, expect_json=False).strip()
        except Exception:
            raise HTTPException(
                status_code=502,
                detail="Text conversion failed. Please try again later.",
                headers={"X-Request-ID": request_id},
            )
    return {"converted": converted}


@app.get("/audio/{filename}")
def get_audio(filename: str):
    """Serve non-expired in-memory MP3 bytes."""
    if not filename.endswith(".mp3") or "/" in filename or "\\" in filename:
        raise HTTPException(status_code=404, detail="Audio file not found")
    audio = get_cached_audio(filename)
    if audio is None:
        raise HTTPException(status_code=404, detail="Audio file expired or not found")
    return Response(content=audio, media_type="audio/mpeg")

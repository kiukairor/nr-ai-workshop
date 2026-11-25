"""New Relic AI monitoring workshop app.

A small FastAPI service that calls an LLM through an official SDK:

  LLM_PROVIDER=local    OpenAI SDK -> local Qwen model, no key      llm_openai.py
  LLM_PROVIDER=gemini   Google Gen AI SDK, GEMINI_API_KEY           llm_gemini.py

(Extras, not part of the workshop: LLM_PROVIDER=openai and anthropic.)

The New Relic Python agent (started by `newrelic-admin run-program`, see the
Dockerfile) instruments these SDKs automatically: there is no tracing code in
this app. The only New Relic API calls are the optional extras (custom LLM
attributes, user feedback, health-check ignore).
"""

import asyncio
import logging
import math
import os
import random
import re
import time
import uuid

import httpx
import newrelic.agent
from fastapi import FastAPI
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from pydantic import BaseModel

from llm_common import SYSTEM_PROMPT, Answer

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("workshop")

LLM_PROVIDER = (os.getenv("LLM_PROVIDER") or "local").lower()
if LLM_PROVIDER == "gemini":
    import llm_gemini as sdk

    llm = sdk.GeminiProvider()
elif LLM_PROVIDER in ("local", "openai"):
    import llm_openai as sdk

    llm = sdk.OpenAIProvider(local=LLM_PROVIDER == "local")
elif LLM_PROVIDER == "anthropic":
    try:
        import llm_anthropic as sdk
    except ImportError:
        raise SystemExit("The anthropic SDK is not in this image. Rebuild with: docker build --build-arg EXTRAS=true app")
    llm = sdk.AnthropicProvider()
else:
    raise SystemExit(f"LLM_PROVIDER must be local or gemini (got {LLM_PROVIDER!r}).")

IS_LOCAL = LLM_PROVIDER == "local"
STREAM_INCLUDE_USAGE = (os.getenv("STREAM_INCLUDE_USAGE") or "true").lower() == "true"
LOADGEN_ENABLED = (os.getenv("LOADGEN_ENABLED") or "true").lower() == "true"
# The local model is free and private to this laptop: generate traffic forever.
# A hosted model has a quota (and with a shared workshop key, everybody draws on the
# same one), so the generator is slow there, stops by itself, and stops at the first
# "quota exceeded" answer. 0 requests = never stop.
_PACE = {"local": (8, 0), "gemini": (60, 15)}.get(LLM_PROVIDER, (20, 60))
LOADGEN_INTERVAL = float(os.getenv("LOADGEN_INTERVAL_SECONDS") or _PACE[0])
LOADGEN_MAX_REQUESTS = int(os.getenv("LOADGEN_MAX_REQUESTS") or _PACE[1])

# --- tiny knowledge base for the RAG endpoint ------------------------------
KB = [
    "New Relic AI monitoring records every LLM call as LlmChatCompletionSummary and LlmChatCompletionMessage events.",
    "Token usage is read from the usage object of the model response; OpenAI streaming calls need stream_options include_usage.",
    "The New Relic free tier includes 100 GB of data ingest per month and one full platform user.",
    "Distributed tracing links the web request, the embedding call and the chat completion into a single trace.",
    "Time to first token measures how long a streaming response takes before the first chunk arrives.",
    "User feedback such as thumbs up or thumbs down is stored in LlmFeedbackMessage events and tied to the trace id.",
    "Qwen2.5-0.5B-Instruct is a small Apache-2.0 language model from Alibaba Cloud that runs on a laptop CPU.",
    "NRQL is the New Relic Query Language; FROM LlmChatCompletionSummary SELECT average(duration) FACET request.model is a typical query.",
]
_kb_vectors: list[list[float]] = []

# --- fake order system for the tool-calling endpoint ------------------------
ORDERS = {"1001": "shipped, arriving Thursday", "1002": "being packed", "1003": "delayed by customs"}

app = FastAPI(title="New Relic AI monitoring workshop")


class Ask(BaseModel):
    message: str = "What is observability?"
    conversation_id: str | None = None
    mode: str | None = None  # used by /api/error
    include_usage: bool | None = None  # used by /api/chat/stream


class Feedback(BaseModel):
    trace_id: str
    rating: str  # "thumbs_up" / "thumbs_down"
    message: str | None = None


def _llm_attrs(scenario: str, conversation_id: str | None):
    """Custom attributes copied by the agent onto every Llm* event in the block.

    They arrive in New Relic as llm.scenario, llm.provider and llm.conversation_id.
    """
    return newrelic.agent.WithLlmCustomAttributes(
        {"scenario": scenario, "provider": LLM_PROVIDER, "conversation_id": conversation_id or str(uuid.uuid4())}
    )


def _reply(answer: Answer, started: float, **more) -> dict:
    return {
        "answer": answer.text,
        "provider": LLM_PROVIDER,
        "model": answer.model,
        "duration_ms": round((time.time() - started) * 1000),
        "prompt_tokens": answer.prompt_tokens,
        "completion_tokens": answer.completion_tokens,
        "trace_id": newrelic.agent.current_trace_id(),
        **answer.extra,
        **more,
    }


def _llm_error(exc: Exception, mode: str | None = None) -> JSONResponse:
    """An LLM call failed: report it to New Relic errors inbox, answer with a clean 502."""
    newrelic.agent.notice_error(error=(type(exc), exc, exc.__traceback__))
    quota = 429 in (getattr(exc, "code", None), getattr(exc, "status_code", None))
    return JSONResponse(
        status_code=502,
        content={"error": type(exc).__name__, "detail": str(exc)[:300], "mode": mode, "quota_exceeded": quota,
                 "trace_id": newrelic.agent.current_trace_id()},
    )


for _error_class in sdk.ERRORS:  # any endpoint: wrong key, no credit, rate limit, ...
    app.add_exception_handler(_error_class, lambda request, exc: _llm_error(exc))


@app.get("/")
async def index():
    return FileResponse(os.path.join(os.path.dirname(__file__), "static", "index.html"))


@app.get("/healthz")
async def healthz():
    newrelic.agent.ignore_transaction()  # keep the Docker health check out of New Relic
    return {"ok": True}


@app.get("/api/info")
async def info():
    newrelic.agent.ignore_transaction()
    return {"provider": LLM_PROVIDER, "model": llm.model, "error_modes": llm.error_modes}


@app.post("/api/chat")
async def chat(ask: Ask):
    """1. Plain chat completion."""
    started = time.time()
    with _llm_attrs("chat", ask.conversation_id):
        answer = await llm.chat(ask.message, SYSTEM_PROMPT)
    return _reply(answer, started)


@app.post("/api/chat/stream")
async def chat_stream(ask: Ask):
    """2. Streaming chat completion (plain text chunks)."""
    include_usage = STREAM_INCLUDE_USAGE if ask.include_usage is None else ask.include_usage
    trace_id = newrelic.agent.current_trace_id()

    async def generate():
        with _llm_attrs("stream", ask.conversation_id):
            try:
                async for text in llm.stream(ask.message, SYSTEM_PROMPT, include_usage=include_usage):
                    yield text
            except sdk.ERRORS as exc:  # the HTTP status is already sent, so say it in the body
                newrelic.agent.notice_error()
                yield f"[{type(exc).__name__}] {str(exc)[:300]}"

    return StreamingResponse(generate(), media_type="text/plain", headers={"X-Trace-Id": trace_id or ""})


def _cosine(a: list[float], b: list[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b))
    return dot / ((math.sqrt(sum(x * x for x in a)) * math.sqrt(sum(y * y for y in b))) or 1.0)


def _words(text: str) -> set[str]:
    return set(re.findall(r"[a-z0-9]{3,}", text.lower()))


async def _retrieve(question: str) -> list[int]:
    """Return the indexes of the two most relevant KB entries."""
    global _kb_vectors
    if llm.embed is None:  # provider without an embeddings API: plain keyword overlap
        q = _words(question)
        return sorted(range(len(KB)), key=lambda i: len(q & _words(KB[i])), reverse=True)[:2]
    if not _kb_vectors:
        _kb_vectors = await llm.embed(KB)
    qv = (await llm.embed([question]))[0]
    return sorted(range(len(KB)), key=lambda i: _cosine(qv, _kb_vectors[i]), reverse=True)[:2]


@app.post("/api/rag")
async def rag(ask: Ask):
    """3. Two-step chain: embed the question, retrieve context, then complete."""
    started = time.time()
    with _llm_attrs("rag", ask.conversation_id):
        ranked = await _retrieve(ask.message)
        context = "\n".join(f"- {KB[i]}" for i in ranked)
        answer = await llm.chat(ask.message, f"{SYSTEM_PROMPT}\nUse only this context:\n{context}", temperature=0.2)
    return _reply(answer, started, context=[KB[i] for i in ranked])


@newrelic.agent.function_trace(name="get_order_status")
def get_order_status(order_id: str) -> str:
    return ORDERS.get(str(order_id).strip(), "unknown order")


@app.post("/api/tool")
async def tool(ask: Ask):
    """4. Tool calling: the model asks for a function, we run it, the model answers."""
    started = time.time()
    with _llm_attrs("tool", ask.conversation_id):
        answer = await llm.tool_chat(ask.message, get_order_status)
    return _reply(answer, started)


@app.post("/api/error")
async def error(ask: Ask):
    """5. Fails on demand. The modes depend on the provider, see /api/info."""
    mode = ask.mode if ask.mode in llm.error_modes else random.choice(llm.error_modes)
    with _llm_attrs(f"error-{mode}", ask.conversation_id):
        try:
            await llm.fail(mode, SYSTEM_PROMPT)
        except sdk.ERRORS as exc:
            return _llm_error(exc, mode)
    return {"answer": "unexpectedly succeeded", "mode": mode}


@app.post("/api/feedback")
async def feedback(fb: Feedback):
    """6. Thumbs up / down, stored as an LlmFeedbackMessage event tied to the trace."""
    newrelic.agent.record_llm_feedback_event(trace_id=fb.trace_id, rating=fb.rating, message=fb.message or "")
    return {"recorded": True}


# --- built-in load generator -------------------------------------------------
QUESTIONS = [
    "What is observability?",
    "Explain distributed tracing in one sentence.",
    "What is the difference between a metric and a log?",
    "Why do token counts matter for LLM cost?",
    "What does time to first token mean?",
    "Give me one tip to reduce LLM latency.",
]
RAG_QUESTIONS = [
    "Which events does New Relic AI monitoring record?",
    "How much data is in the New Relic free tier?",
    "How do I get token counts for streaming calls?",
    "What licence does the Qwen model use?",
]
TOOL_QUESTIONS = ["Where is my order 1001?", "What is the status of order 1003?", "Has order 1002 shipped yet?"]


async def _loadgen():
    base = "http://127.0.0.1:8000"
    async with httpx.AsyncClient(timeout=180) as http:
        waited = 0
        while llm.health_url:  # local model only: wait until it is up
            try:
                if (await http.get(llm.health_url)).status_code == 200:
                    break
            except httpx.HTTPError:
                pass
            waited += 2
            if waited % 30 == 0:
                log.warning("still waiting for the local model at %s. Is COMPOSE_PROFILES=local set in .env?", llm.health_url)
            await asyncio.sleep(2)
        limit = f", stops after {LOADGEN_MAX_REQUESTS} requests" if LOADGEN_MAX_REQUESTS else ""
        log.info("load generator started (every %.0fs%s). Set LOADGEN_ENABLED=false to turn it off.", LOADGEN_INTERVAL, limit)
        sent = 0
        while not LOADGEN_MAX_REQUESTS or sent < LOADGEN_MAX_REQUESTS:
            scenario = random.choices(["chat", "stream", "rag", "tool", "error"], weights=[35, 25, 20, 12, 8])[0]
            conv = str(uuid.uuid4())
            try:
                trace_id = None
                if scenario == "chat":
                    r = await http.post(f"{base}/api/chat", json={"message": random.choice(QUESTIONS), "conversation_id": conv})
                    trace_id = r.json().get("trace_id")
                elif scenario == "stream":
                    r = await http.post(f"{base}/api/chat/stream", json={"message": random.choice(QUESTIONS), "conversation_id": conv})
                    trace_id = r.headers.get("X-Trace-Id")
                elif scenario == "rag":
                    r = await http.post(f"{base}/api/rag", json={"message": random.choice(RAG_QUESTIONS), "conversation_id": conv})
                    trace_id = r.json().get("trace_id")
                elif scenario == "tool":
                    r = await http.post(f"{base}/api/tool", json={"message": random.choice(TOOL_QUESTIONS), "conversation_id": conv})
                    trace_id = r.json().get("trace_id")
                else:
                    r = await http.post(f"{base}/api/error", json={"conversation_id": conv})
                log.info("loadgen %s -> HTTP %s", scenario, r.status_code)
                if r.status_code == 502 and scenario != "stream" and r.json().get("quota_exceeded"):
                    log.warning("the LLM quota is exhausted (HTTP 429): load generator stopped. The buttons still work.")
                    return
                if trace_id and random.random() < 0.3:
                    rating = random.choices(["thumbs_up", "thumbs_down"], weights=[75, 25])[0]
                    await http.post(f"{base}/api/feedback", json={"trace_id": trace_id, "rating": rating})
            except Exception as exc:  # never let the generator die
                log.warning("loadgen %s failed: %s", scenario, exc)
            sent += 1
            await asyncio.sleep(LOADGEN_INTERVAL)
        log.info("load generator stopped after %d requests (LOADGEN_MAX_REQUESTS). The buttons still work.", sent)


@app.on_event("startup")
async def _startup():
    log.info("LLM provider: %s, model: %s", LLM_PROVIDER, llm.model)
    if LOADGEN_ENABLED:
        asyncio.create_task(_loadgen())

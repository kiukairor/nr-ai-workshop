"""The agent (the AI application) of the New Relic AI monitoring workshop.

    browser  ->  web (frontend.py)  ->  orchestrator (orchestrator.py)  ->  agent (this file)  ->  the model

A small FastAPI service with no page of its own. The web app sends, through the orchestrator,
either a free chat message or the name of a *default action*; the agent looks the action up in its
list (ACTIONS below) and carries it out with the model, through an official SDK:

  LLM_PROVIDER=local    OpenAI SDK -> local Qwen model, no key      llm_openai.py
  LLM_PROVIDER=gemini   Google Gen AI SDK, GEMINI_API_KEY (extra)   llm_gemini.py

The New Relic Python agent (started by `newrelic-admin run-program`, see the
Dockerfile) instruments the web framework and these SDKs automatically: there is no
tracing code here. The only New Relic API calls are the optional extras (custom LLM
attributes, user feedback, health-check ignore).
"""

import logging
import math
import os
import random
import re
import time
import uuid

import newrelic.agent
from fastapi import FastAPI
from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import BaseModel

from llm_common import SYSTEM_PROMPT, Answer

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("agent")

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

STREAM_INCLUDE_USAGE = (os.getenv("STREAM_INCLUDE_USAGE") or "true").lower() == "true"

# --- sample data the default actions work on --------------------------------
INCIDENTS = [
    "14:02 checkout-service p95 latency rose from 300 ms to 4 s. 14:05 error rate reached 12 percent, mostly HTTP 503 "
    "from payment-gateway. 14:11 on-call found the payment-gateway connection pool exhausted after a config change "
    "reduced it from 50 to 5. 14:19 the change was rolled back. 14:24 latency and errors returned to normal.",
    "09:30 search-api started returning empty results for 8 percent of queries. 09:41 the index-builder job was found "
    "stuck since 07:00 on a full disk. 09:55 old snapshots were deleted and the job restarted. 10:20 the index was "
    "fresh again and results were complete.",
    "22:10 login failures jumped to 30 percent. 22:14 the auth-service certificate was found expired at 22:00. "
    "22:31 a new certificate was deployed. 22:35 logins recovered.",
]
TICKETS = [
    "I was charged twice for my subscription this month.",
    "The export button crashes the page every time I click it.",
    "Love the new dashboard, great job!",
    "Your support team solved my problem in five minutes, thank you.",
    "I have been waiting three weeks for a refund and nobody answers.",
]
ORDERS = {"1001": "shipped, arriving Thursday", "1002": "being packed", "1003": "delayed by customs"}
ORDER_QUESTIONS = ["Where is my order 1001?", "What is the status of order 1003?", "Has order 1002 shipped yet?"]
KB = [
    "New Relic AI monitoring records every LLM call as LlmChatCompletionSummary and LlmChatCompletionMessage events.",
    "Token usage is read from the usage object of the model response; OpenAI streaming calls need stream_options include_usage.",
    "The New Relic free tier includes 100 GB of data ingest per month and one full platform user.",
    "Distributed tracing links the browser click, the web app, the agent and the model call into a single trace.",
    "Time to first token measures how long a streaming response takes before the first chunk arrives.",
    "User feedback such as thumbs up or thumbs down is stored in LlmFeedbackMessage events and tied to the trace id.",
    "Qwen3-0.6B is a small Apache-2.0 language model from Alibaba Cloud that runs on a laptop CPU.",
    "NRQL is the New Relic Query Language; FROM LlmChatCompletionSummary SELECT average(duration) FACET request.model is a typical query.",
]
KB_QUESTIONS = [
    "Which events does New Relic AI monitoring record?",
    "How much data is in the New Relic free tier?",
    "How do I get token counts for streaming calls?",
    "What licence does the Qwen model use?",
]
_kb_vectors: list[list[float]] = []

app = FastAPI(title="New Relic AI monitoring workshop: agent")


class Ask(BaseModel):
    message: str = "What is observability?"
    conversation_id: str | None = None
    include_usage: bool | None = None  # used by /api/chat/stream


class Act(BaseModel):
    action: str
    conversation_id: str | None = None


class Feedback(BaseModel):
    trace_id: str
    rating: str  # "thumbs_up" / "thumbs_down"
    message: str | None = None


def _llm_attrs(scenario: str, conversation_id: str | None):
    """Custom attributes copied by the New Relic agent onto every Llm* event in the block.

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


def _llm_error(exc: Exception, **more) -> JSONResponse:
    """An LLM call failed: report it to New Relic errors inbox, answer with a clean 502."""
    newrelic.agent.notice_error(error=(type(exc), exc, exc.__traceback__))
    quota = 429 in (getattr(exc, "code", None), getattr(exc, "status_code", None))
    return JSONResponse(
        status_code=502,
        content={"error": type(exc).__name__, "detail": str(exc)[:300], "quota_exceeded": quota,
                 "trace_id": newrelic.agent.current_trace_id(), **more},
    )


for _error_class in sdk.ERRORS:  # any endpoint: wrong key, no credit, rate limit, ...
    app.add_exception_handler(_error_class, lambda request, exc: _llm_error(exc))


# --- the default actions ------------------------------------------------------
# Each one is a plain function. The web app only sends the *name*; what the action
# does, which data it works on and how it uses the model is decided here.

async def summarize_incident() -> dict:
    """One completion over an incident timeline."""
    incident = random.choice(INCIDENTS)
    answer = await llm.chat(
        incident, "You are an SRE assistant. Summarise the incident timeline in two short sentences: what broke and what fixed it.",
        temperature=0.2,
    )
    return {"answer": answer, "input": incident}


async def ticket_sentiment() -> dict:
    """A one-word classification. Small models get this wrong now and then: go and find those in New Relic."""
    ticket = random.choice(TICKETS)
    answer = await llm.chat(ticket, "Is the customer message positive, negative or neutral? Answer with one word.", temperature=0)
    return {"answer": answer, "input": ticket}


@newrelic.agent.function_trace(name="get_order_status")
def get_order_status(order_id: str) -> str:
    return ORDERS.get(str(order_id).strip(), "unknown order")


async def order_status() -> dict:
    """Tool calling: the model asks for get_order_status, the agent runs it, the model answers."""
    question = random.choice(ORDER_QUESTIONS)
    return {"answer": await llm.tool_chat(question, get_order_status), "input": question}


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


async def ask_docs() -> dict:
    """RAG: embed the question, retrieve context from a tiny knowledge base, then complete."""
    question = random.choice(KB_QUESTIONS)
    ranked = await _retrieve(question)
    context = "\n".join(f"- {KB[i]}" for i in ranked)
    answer = await llm.chat(question, f"{SYSTEM_PROMPT}\nUse only this context:\n{context}", temperature=0.2)
    return {"answer": answer, "input": question, "context": [KB[i] for i in ranked]}


async def break_it() -> dict:
    """An LLM call that fails on purpose (which failure depends on the provider)."""
    mode = random.choice(llm.error_modes)
    newrelic.agent.add_custom_attribute("error_mode", mode)
    await llm.fail(mode, SYSTEM_PROMPT)  # raises; handled like any other LLM error
    return {"answer": Answer(text="unexpectedly succeeded"), "input": mode}


ACTIONS = {
    "summarize_incident": ("Summarise an incident", "One completion over an incident timeline.", summarize_incident),
    "order_status": ("Look up an order", "Tool call: the model asks for a function, the agent runs it, the model answers.", order_status),
    "ask_docs": ("Ask the docs", "RAG: an embedding call, a lookup in a tiny knowledge base, then a completion.", ask_docs),
    "ticket_sentiment": ("Rate a support ticket", "A one-word classification. Is the tiny model always right?", ticket_sentiment),
    "break_it": ("Break it", "An LLM error on purpose, to go and find in New Relic.", break_it),
}


@app.get("/healthz")
async def healthz():
    newrelic.agent.ignore_transaction()  # keep the Docker health check out of New Relic
    return {"ok": True}


@app.get("/api/info")
async def info():
    newrelic.agent.ignore_transaction()
    return {
        "provider": LLM_PROVIDER,
        "model": llm.model,
        "newrelic_connected": newrelic.agent.application_settings() is not None,
        "newrelic_app": os.getenv("NEW_RELIC_APP_NAME", ""),
        "actions": [{"id": name, "label": label, "about": about} for name, (label, about, _) in ACTIONS.items()],
    }


@app.post("/api/chat")
async def chat(ask: Ask):
    """Free chat: one completion."""
    started = time.time()
    with _llm_attrs("chat", ask.conversation_id):
        answer = await llm.chat(ask.message, SYSTEM_PROMPT)
    return _reply(answer, started)


@app.post("/api/chat/stream")
async def chat_stream(ask: Ask):
    """Free chat, streamed (plain text chunks)."""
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


@app.post("/api/action")
async def action(act: Act):
    """A default action: look the name up in ACTIONS and carry it out with the model."""
    if act.action not in ACTIONS:
        return JSONResponse(status_code=404, content={"error": "unknown action", "detail": f"known actions: {', '.join(ACTIONS)}"})
    started = time.time()
    newrelic.agent.add_custom_attribute("action", act.action)  # on the Transaction and its spans
    with _llm_attrs(act.action, act.conversation_id):
        try:
            result = await ACTIONS[act.action][2]()
        except sdk.ERRORS as exc:
            return _llm_error(exc, action=act.action)
    answer = result.pop("answer")
    return _reply(answer, started, action=act.action, **result)


@app.post("/api/feedback")
async def feedback(fb: Feedback):
    """Thumbs up / down, stored as an LlmFeedbackMessage event tied to the trace."""
    newrelic.agent.record_llm_feedback_event(trace_id=fb.trace_id, rating=fb.rating, message=fb.message or "")
    return {"recorded": True}


@app.on_event("startup")
async def _startup():
    log.info("agent ready. LLM provider: %s, model: %s, actions: %s", LLM_PROVIDER, llm.model, ", ".join(ACTIONS))

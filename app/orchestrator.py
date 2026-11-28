"""The orchestrator (the OpenTelemetry hop) of the New Relic AI monitoring workshop.

    browser  ->  web (frontend.py)  ->  orchestrator (this file)  ->  agent (agent.py)  ->  the model

A deliberately tiny service, and a placeholder: it stands where the part of an AI
application that chooses between agents would be. It receives each chat or action from
the web app, decides which agent should carry it out, and passes it on. The registry
below holds one agent today, so the decision is trivial; the hop is here to show two things:

  * a service instrumented with OpenTelemetry sitting in the middle of a trace whose
    other services use New Relic agents, and the trace staying in one piece;
  * where a second agent would plug in.

There is no New Relic agent in this container. `opentelemetry-instrument` (see
otel_start.py) traces the outgoing httpx call, passes the W3C trace headers on, and
sends spans, metrics and logs to New Relic over OTLP. The OpenTelemetry code in this
file is two things: the three attributes that record the choice of agent, and one line
at the bottom that instruments the web framework without its per-chunk "http send"
spans (a streamed answer would otherwise add a span for every chunk).
"""

import logging
import os

import httpx
from fastapi import Body, FastAPI
from fastapi.responses import JSONResponse, StreamingResponse
from opentelemetry import trace
from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("orchestrator")

# The agents this orchestrator knows. One today. A request may name one ("agent": "..."),
# otherwise it goes to the default.
AGENTS = {"assistant": (os.getenv("AGENT_URL") or "http://agent:8000").rstrip("/")}
DEFAULT_AGENT = "assistant"

app = FastAPI(title="New Relic AI monitoring workshop: orchestrator")
http: httpx.AsyncClient  # created at startup


def _choose_agent(payload: dict, kind: str) -> str:
    """Pick the agent for this request and write the decision on the current span."""
    wanted = payload.get("agent")
    name = wanted if wanted in AGENTS else DEFAULT_AGENT
    span = trace.get_current_span()
    span.set_attribute("workshop.orchestrator.agent", name)
    span.set_attribute("workshop.orchestrator.reason", "named in the request" if wanted in AGENTS else "default agent")
    span.set_attribute("workshop.request.kind", payload.get("action") or kind)
    return AGENTS[name]


def _agent_down(exc: Exception) -> JSONResponse:
    span = trace.get_current_span()
    span.record_exception(exc)
    span.set_status(trace.Status(trace.StatusCode.ERROR, type(exc).__name__))
    return JSONResponse(status_code=503, content={"error": "agent unavailable", "detail": f"{type(exc).__name__}: {exc}"[:300],
                                                  "trace_id": format(span.get_span_context().trace_id, "032x")})


async def _forward(path: str, payload: dict, kind: str) -> JSONResponse:
    try:
        r = await http.post(_choose_agent(payload, kind) + path, json=payload)
    except httpx.HTTPError as exc:
        return _agent_down(exc)
    return JSONResponse(status_code=r.status_code, content=r.json())


@app.get("/healthz")
async def healthz():
    return {"ok": True}


@app.get("/api/info")
async def info():
    """What the agent offers, plus which orchestrator passed it on. Not traced (see OTEL_PYTHON_EXCLUDED_URLS)."""
    try:
        data = (await http.get(AGENTS[DEFAULT_AGENT] + "/api/info")).json()
    except httpx.HTTPError as exc:
        return JSONResponse(status_code=503, content={"error": "agent unavailable", "detail": str(exc)[:300]})
    data["orchestrator"] = {"service": os.getenv("OTEL_SERVICE_NAME", ""), "agents": sorted(AGENTS),
                      "otlp_endpoint": os.getenv("OTEL_EXPORTER_OTLP_ENDPOINT", ""),
                      "problem": os.getenv("ORCHESTRATOR_PROBLEM") or None}
    return data


@app.post("/api/chat")
async def chat(payload: dict = Body(...)):
    return await _forward("/api/chat", payload, "chat")


@app.post("/api/action")
async def action(payload: dict = Body(...)):
    return await _forward("/api/action", payload, "action")


@app.post("/api/feedback")
async def feedback(payload: dict = Body(...)):
    return await _forward("/api/feedback", payload, "feedback")


@app.post("/api/chat/stream")
async def chat_stream(payload: dict = Body(...)):
    """Pass the agent's token stream straight through."""
    try:
        target = _choose_agent(payload, "chat-stream")
        upstream = await http.send(http.build_request("POST", target + "/api/chat/stream", json=payload), stream=True)
    except httpx.HTTPError as exc:
        return _agent_down(exc)

    async def relay():
        try:
            async for chunk in upstream.aiter_bytes():
                yield chunk
        finally:
            await upstream.aclose()

    return StreamingResponse(relay(), status_code=upstream.status_code, media_type="text/plain",
                             headers={"X-Trace-Id": upstream.headers.get("X-Trace-Id", "")})


@app.on_event("startup")
async def _startup():
    global http
    http = httpx.AsyncClient(timeout=180)
    log.info("orchestrator ready. Agents: %s. Spans go to %s as service %s", AGENTS,
             os.getenv("OTEL_EXPORTER_OTLP_ENDPOINT", "?"), os.getenv("OTEL_SERVICE_NAME", "?"))


# Incoming requests: one server span each. Done here instead of by the automatic FastAPI
# instrumentation (switched off in docker-compose.yml) only to pass exclude_spans.
FastAPIInstrumentor.instrument_app(app, exclude_spans=["receive", "send"])

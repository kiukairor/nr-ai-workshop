"""The web app (the entry point) of the New Relic AI monitoring workshop.

    browser  ->  web (this file)  ->  orchestrator (orchestrator.py)  ->  agent (agent.py)  ->  the model

It serves the page and passes every request on to the orchestrator over HTTP, which hands it
to the agent. It never talks to the model itself. Those hops are the point: one click
becomes one distributed trace across the browser, this app, the orchestrator, the agent and
the LLM call.

There is no tracing code here either. The New Relic Python agent (started by
`newrelic-admin run-program`, see the Dockerfile):
  * traces the incoming request and the outgoing httpx call, and adds the W3C trace
    headers to that call so the orchestrator's and the agent's work join the same trace
    (the orchestrator is instrumented with OpenTelemetry, which reads the same headers);
  * inserts the New Relic browser agent into the HTML page by itself, which is what
    makes the trace start in the browser.
The one New Relic-specific helper is the "browser tracing" warm-up further down, which
only matters during the first minutes of a brand-new app.
"""

import asyncio
import logging
import os
import random
import time
import uuid

import httpx
import newrelic.agent
from fastapi import Body, FastAPI
from fastapi.responses import HTMLResponse, JSONResponse, Response, StreamingResponse

import nrcheck

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("web")

ORCHESTRATOR_URL = (os.getenv("ORCHESTRATOR_URL") or "http://orchestrator:8000").rstrip("/")
LOADGEN_ENABLED = (os.getenv("LOADGEN_ENABLED") or "true").lower() == "true"
LOADGEN_INTERVAL = float(os.getenv("LOADGEN_INTERVAL_SECONDS") or 20)
LOADGEN_MAX_REQUESTS = int(os.getenv("LOADGEN_MAX_REQUESTS") or 0)  # 0 = never stop

with open(os.path.join(os.path.dirname(__file__), "static", "index.html"), encoding="utf-8") as _f:
    INDEX_HTML = _f.read()
# The page's typefaces (Archivo, Inter Tight, Geist Mono) ship in the image, so the page
# never fetches anything from the internet. Read once at start.
_FONT_DIR = os.path.join(os.path.dirname(__file__), "static", "fonts")
FONTS: dict[str, bytes] = {}
if os.path.isdir(_FONT_DIR):
    for _name in os.listdir(_FONT_DIR):
        if _name.endswith(".woff2"):
            with open(os.path.join(_FONT_DIR, _name), "rb") as _f:
                FONTS[_name] = _f.read()

app = FastAPI(title="New Relic AI monitoring workshop: web")
downstream: httpx.AsyncClient  # created at startup; talks to the orchestrator
_background: list[asyncio.Task] = []  # keeps the background tasks referenced


def _downstream_down(exc: Exception) -> JSONResponse:
    newrelic.agent.notice_error()
    return JSONResponse(status_code=503, content={"error": "orchestrator unavailable", "detail": f"{type(exc).__name__}: {exc}"[:300],
                                                  "trace_id": newrelic.agent.current_trace_id()})


async def _forward(path: str, payload: dict) -> JSONResponse:
    """POST the payload to the orchestrator and hand the answer (and status code) back to the browser."""
    try:
        r = await downstream.post(path, json=payload)
    except httpx.HTTPError as exc:
        return _downstream_down(exc)
    return JSONResponse(status_code=r.status_code, content=r.json())


@app.get("/")
async def index():
    global _first_page_view
    _first_page_view = _first_page_view or time.monotonic()
    # no-store: the page carries the browser agent configuration, which changes once
    # (see "browser tracing" below), so the browser must not reuse an old copy.
    return HTMLResponse(INDEX_HTML, headers={"Cache-Control": "no-store"})


@app.get("/fonts/{name}")
async def font(name: str):
    newrelic.agent.ignore_transaction()  # a typeface is not part of the story in New Relic
    data = FONTS.get(name)
    if data is None:
        return Response(status_code=404)
    return Response(data, media_type="font/woff2", headers={"Cache-Control": "public, max-age=31536000, immutable"})


@app.get("/healthz")
async def healthz():
    newrelic.agent.ignore_transaction()  # keep the Docker health check out of New Relic
    return {"ok": True}


@app.get("/api/info")
async def info():
    newrelic.agent.ignore_transaction()
    try:
        return (await downstream.get("/api/info")).json()
    except httpx.HTTPError as exc:
        return JSONResponse(status_code=503, content={"error": "orchestrator unavailable", "detail": str(exc)[:300]})


# --- browser tracing ------------------------------------------------------------
# The browser agent in the page is inserted by the New Relic APM agent, from a
# configuration New Relic sends when the APM agent connects. To start a trace in the
# browser, that configuration must carry the account id and the browser application id.
# On the very first start of a new app it cannot: the browser application does not exist
# yet. New Relic creates it when the first page view arrives, and the APM agent gets the
# complete configuration the next time it connects.
#
# So: once a first page view has been served, this app asks its New Relic agent to
# reconnect (the same internal restart the agent does when New Relic tells it to), a few
# times if needed. The page polls /api/status, says in plain words where traces start
# right now, and reloads itself when it flips. Until then everything works; traces just
# start at this app instead of in the browser.
_first_page_view = 0.0
_started = time.monotonic()
_warmup = "waiting"  # waiting -> warming -> on | gave_up
_network: dict = {"at": 0.0, "ok": True}


def _browser_config() -> dict:
    settings = newrelic.agent.application_settings()
    loader = (getattr(settings, "js_agent_loader", None) or "") if settings else ""
    return {"agent": bool(loader), "tracing": '"accountID"' in loader and '"agentID"' in loader}


async def _why_not_connected() -> str:
    """The New Relic agent of this app has no session. Say why, in plain words."""
    problem = nrcheck.key_problem()
    if problem:
        return problem
    if time.monotonic() - _network["at"] > 20:
        _network.update(at=time.monotonic(), ok=await nrcheck.reachable(nrcheck.collector_host()))
    if not _network["ok"]:
        return f"Cannot reach {nrcheck.collector_host()} on port 443. A VPN, proxy or firewall is probably blocking it."
    if time.monotonic() - _started < 30:
        return "Still connecting. Give it a few seconds."
    return "New Relic did not accept the licence key. Copy the INGEST - LICENSE key again (all 40 characters) into .env, then run: docker compose up -d"


@app.get("/api/status")
async def status():
    """What the page shows at the top: is New Relic connected, and where do traces start?"""
    newrelic.agent.ignore_transaction()
    settings = newrelic.agent.application_settings()
    connected = settings is not None
    nr = {"connected": connected, "region": nrcheck.region(), "app": os.getenv("NEW_RELIC_APP_NAME", "")}
    if not connected:
        nr["problem"] = await _why_not_connected()
    try:
        info = (await downstream.get("/api/info", timeout=5)).json()
        nr["agent_app_connected"] = bool(info.get("newrelic_connected"))
        nr["orchestrator_service"] = (info.get("orchestrator") or {}).get("service") or ""
        nr["orchestrator_problem"] = (info.get("orchestrator") or {}).get("problem")
        nr["agent_app"] = info.get("newrelic_app") or ""
    except Exception:
        nr["agent_app_connected"] = None  # the orchestrator or the agent container is not answering
    browser = _browser_config()
    browser["state"] = "on" if browser["tracing"] else _warmup
    return {"newrelic": nr, "browser": browser}


def _reconnect_newrelic_agent():
    from newrelic.core.agent import agent_instance  # internal API of the pinned agent version

    settings = newrelic.agent.application_settings()
    application = agent_instance().application(settings.app_name)
    application.internal_agent_shutdown(restart=True)


async def _browser_tracing_warmup():
    global _warmup
    attempts = 0
    while attempts < 10:
        await asyncio.sleep(10)
        state = _browser_config()
        if state["tracing"]:
            _warmup = "on"
            log.info("browser tracing is on: the page now starts its traces in the browser")
            return
        # nothing to do before New Relic has seen a page view (and had a moment to register it)
        if not state["agent"] or not _first_page_view:
            continue
        _warmup = "warming"
        if time.monotonic() - _first_page_view < 30:
            continue
        attempts += 1
        log.info("browser tracing: asking New Relic for the complete browser configuration (attempt %d)", attempts)
        try:
            await asyncio.to_thread(_reconnect_newrelic_agent)
        except Exception as exc:
            log.warning("browser tracing: reconnect failed: %s", exc)
            break
        await asyncio.sleep(20)  # give the agent time to reconnect before looking again
    if _browser_config()["tracing"]:
        _warmup = "on"
        log.info("browser tracing is on: the page now starts its traces in the browser")
        return
    _warmup = "gave_up"
    log.warning("browser tracing is still off. Traces start at this app. Try: docker compose restart web")


@app.post("/api/chat")
async def chat(payload: dict = Body(...)):
    return await _forward("/api/chat", payload)


@app.post("/api/action")
async def action(payload: dict = Body(...)):
    return await _forward("/api/action", payload)


@app.post("/api/feedback")
async def feedback(payload: dict = Body(...)):
    return await _forward("/api/feedback", payload)


@app.post("/api/chat/stream")
async def chat_stream(payload: dict = Body(...)):
    """Pass the token stream (agent -> orchestrator -> here) straight through to the browser."""
    try:
        upstream = await downstream.send(downstream.build_request("POST", "/api/chat/stream", json=payload), stream=True)
    except httpx.HTTPError as exc:
        return _downstream_down(exc)

    async def relay():
        try:
            async for chunk in upstream.aiter_bytes():
                yield chunk
        finally:
            await upstream.aclose()

    return StreamingResponse(relay(), status_code=upstream.status_code, media_type="text/plain",
                             headers={"X-Trace-Id": upstream.headers.get("X-Trace-Id", "")})


# --- built-in traffic generator ------------------------------------------------
# Calls this app's own endpoints, so every generated request is a full
# web -> orchestrator -> agent -> model trace (without a browser span: there is no browser).
QUESTIONS = [
    "What is observability?",
    "Explain distributed tracing in one sentence.",
    "What is the difference between a metric and a log?",
    "Why do token counts matter for LLM cost?",
    "What does time to first token mean?",
    "Give me one tip to reduce LLM latency.",
]


async def _loadgen():
    me = "http://127.0.0.1:8000"
    async with httpx.AsyncClient(timeout=180) as http:
        actions: list[str] = []
        while not actions:  # wait until the agent answers
            try:
                actions = [a["id"] for a in (await downstream.get("/api/info")).json()["actions"]]
            except Exception:
                await asyncio.sleep(3)
        limit = f", stops after {LOADGEN_MAX_REQUESTS} requests" if LOADGEN_MAX_REQUESTS else ""
        log.info("load generator started (every %.0fs%s). Set LOADGEN_ENABLED=false to turn it off.", LOADGEN_INTERVAL, limit)
        sent = 0
        while not LOADGEN_MAX_REQUESTS or sent < LOADGEN_MAX_REQUESTS:
            kind = random.choices(["chat", "stream", "action"], weights=[30, 20, 50])[0]
            conv = str(uuid.uuid4())
            try:
                trace_id = None
                if kind == "chat":
                    r = await http.post(f"{me}/api/chat", json={"message": random.choice(QUESTIONS), "conversation_id": conv})
                    trace_id = r.json().get("trace_id")
                elif kind == "stream":
                    r = await http.post(f"{me}/api/chat/stream", json={"message": random.choice(QUESTIONS), "conversation_id": conv})
                    trace_id = r.headers.get("X-Trace-Id")
                else:
                    # "break_it" is in the list once, so about one generated request in ten fails on purpose
                    kind = random.choice(actions + [a for a in actions if a != "break_it"])
                    r = await http.post(f"{me}/api/action", json={"action": kind, "conversation_id": conv})
                    trace_id = r.json().get("trace_id") if r.status_code == 200 else None
                log.info("loadgen %s -> HTTP %s", kind, r.status_code)
                if r.status_code == 502 and kind != "stream" and r.json().get("quota_exceeded"):
                    log.warning("the LLM quota is exhausted (HTTP 429): load generator stopped. The buttons still work.")
                    return
                if trace_id and random.random() < 0.3:
                    rating = random.choices(["thumbs_up", "thumbs_down"], weights=[75, 25])[0]
                    await http.post(f"{me}/api/feedback", json={"trace_id": trace_id, "rating": rating})
            except Exception as exc:  # never let the generator die
                log.warning("loadgen %s failed: %s", kind, exc)
            sent += 1
            await asyncio.sleep(LOADGEN_INTERVAL)
        log.info("load generator stopped after %d requests (LOADGEN_MAX_REQUESTS). The buttons still work.", sent)


@app.on_event("startup")
async def _startup():
    global downstream
    downstream = httpx.AsyncClient(base_url=ORCHESTRATOR_URL, timeout=180)
    log.info("web ready. Requests are passed on to the orchestrator at %s", ORCHESTRATOR_URL)
    _background.append(asyncio.create_task(_browser_tracing_warmup()))
    if LOADGEN_ENABLED:
        _background.append(asyncio.create_task(_loadgen()))

# New Relic AI monitoring workshop

See what an AI application really does, in your own New Relic account: every prompt,
answer, token, latency, error and piece of user feedback, **and the whole path of one
click as a single distributed trace**. A free account is enough.

You run four small containers on your laptop:

```
 your browser ──> web ──────> orchestrator ──────> agent ──────> llm
                (New Relic) (OpenTelemetry) (New Relic)
                   │           │              │
                   └───────────┴──────────────┴──> New Relic (your account)
```

| Container | What it is | Instrumented with | In New Relic |
|---|---|---|---|
| `web` | the entry point: a tiny Python app that serves the page and passes your requests on | New Relic agent | application `ai-workshop-web`, plus a browser application of the same name |
| `orchestrator` | a tiny Python app, and a placeholder: it stands where an AI application chooses which agent gets a request. There is one agent today, so it simply passes each request on | **OpenTelemetry** | service `ai-workshop-orchestrator` |
| `agent` | a tiny Python app that carries out chats and *default actions* with the model | New Relic agent | application `ai-workshop-agent` (this is the AI app) |
| `llm` | Qwen3-0.6B, a small open model running on your CPU. No API key, nothing leaves your laptop | nothing | not an application of its own: it appears as the LLM calls made by `agent` |

Four containers, but only two images to download. `web`, `orchestrator` and `agent` are the
same image (`nr-ai-workshop-app`, about 70 MB), started three times with a different start
command; the instrumentation is attached when each one starts (New Relic agent twice,
OpenTelemetry once). `llm` is the second image (`nr-ai-workshop-llm`, about 480 MB): the model
server with Qwen3-0.6B and a small embedding model inside.

One hop is OpenTelemetry on purpose. Real estates are mixed: some services carry a New
Relic agent, others were instrumented with OpenTelemetry by another team or a vendor.
Both speak the same W3C trace headers, so New Relic stitches them into **one trace**,
and you can see for yourself that it holds in the middle of a request, not only at the
edges.

## What you need

- Docker Desktop on Windows or macOS (Intel or Apple Silicon), or Docker Engine with
  Compose v2 on Linux. On a Mac without Docker Desktop, Colima does the same job:
  [see below](#macos-without-docker-desktop-colima)
- Git
- About 550 MB of download and 2 GB of free memory for Docker (measured: the four
  containers use about 1.1 GB)
- A New Relic account

### macOS without Docker Desktop (Colima)

[Colima](https://github.com/abiosoft/colima) is only the engine. The `docker` command and
its Compose plugin are separate installs:

```bash
brew install colima docker docker-compose
colima start --cpu 4 --memory 4   # Colima's default is 2 GB of memory: too little for the model
docker context use colima         # point docker at Colima, not at Docker Desktop
docker compose version            # must print a version
```

- **`docker compose` is not found.** Homebrew installs Compose as a plugin that Docker has
  to be told about: add `"cliPluginsExtraDirs": ["<prefix>/lib/docker/cli-plugins"]` to
  `~/.docker/config.json`, where `<prefix>` is what `brew --prefix` prints
  (`/opt/homebrew` on Apple Silicon). Or type `docker-compose` wherever this page says
  `docker compose`.
- **Colima was already started with the default size.** `colima stop`, then the
  `colima start` line above; `colima list` shows the size.
- **The page is still <http://localhost:8010>.** Colima forwards the port to your Mac.
- **Something else on your Mac already uses port 8010** (an SSH port-forward, another
  lab): Colima does not report it and `docker compose up` still succeeds, but your browser
  reaches the other program. Check with `lsof -nP -iTCP:8010 -sTCP:LISTEN`; either stop
  what it shows and run `docker compose up -d --force-recreate web`, or put `APP_PORT=8011`
  in `.env` and open <http://localhost:8011>. The names under each hop on the page carry
  your prefix, which tells you whose lab you are looking at.

These steps follow Colima's and Homebrew's own documentation, and the lab has been run this
way on an Apple Silicon Mac with Colima.

## 1. New Relic account and licence key

1. Create an account at <https://newrelic.com/signup> and pick a data region (US or EU;
   both work, there is nothing to configure later).
2. In New Relic, click your name (bottom left) > **API keys**.
3. Find the key of type **INGEST - LICENSE**, click **...** > **Copy key**. It is 40
   characters and ends with `NRAL`. (A key starting with `NRAK-` is the wrong one.)

## 2. Get the lab, add your key and pick a prefix

macOS / Linux (Terminal):

```bash
git clone https://github.com/kiukairor/nr-ai-workshop.git
cd nr-ai-workshop
cp .env.example .env
open -e .env        # macOS; on Linux use any editor
```

Windows (PowerShell):

```powershell
git clone https://github.com/kiukairor/nr-ai-workshop.git
cd nr-ai-workshop
Copy-Item .env.example .env
notepad .env
```

Two lines to fill in, then save and close:

1. `NEW_RELIC_LICENSE_KEY=` : paste your key right after the `=` (no quotes, no spaces).
2. `APP_NAME_PREFIX=` : a short prefix for your names in New Relic, ending with a separator,
   for example `jd-`. Your services are then called `jd-ai-workshop-web`,
   `jd-ai-workshop-orchestrator` and `jd-ai-workshop-agent`. Use letters, digits, `-`, `_` or `.`.
   Leave it empty if the account is yours alone; set it if several people report to the same
   account, so everyone can tell their own services apart.

The rest of this page writes the names without a prefix. If you set one, read
`ai-workshop-web` as `<your prefix>ai-workshop-web`, and so on. The page itself shows your
exact names under each hop.

## 3. Start it

Docker Desktop (or Colima) must be running. Then, in the same folder:

```bash
docker compose up -d --wait
```

The first run downloads two images (about 550 MB). When the command returns, the four
containers are healthy: open <http://localhost:8010>.

Then wait about a minute, until the second status line under the path at the top of the
page says **Traces start in your browser** (it switches by itself). That is all.

## 4. Use the page

The top of the page draws the path of one click, hop by hop: your browser, web app,
orchestrator, agent, model. Under each hop you see how it is instrumented and the name to
look for in New Relic. Green means a New Relic agent, blue means OpenTelemetry, and a hollow
grey marker means not instrumented. A hop or a link that is not traced yet is drawn hollow
or dashed.

Below it there are two tabs.

**Chat**: type anything and send it. The web app passes it to the orchestrator, the
orchestrator to the agent, the agent asks the model. Tick *stream the answer* to get it token by token.

**Default actions**: the page only sends the *name* of an action. The agent knows what
each one means and uses the model to do it:

| Action | What the agent does |
|---|---|
| **Summarise an incident** | one completion over an incident timeline |
| **Look up an order** | tool call: the model asks for `get_order_status`, the agent runs it, the model answers (two LLM calls) |
| **Ask the docs** | RAG: an embedding call, a lookup in a tiny knowledge base, then a completion |
| **Rate a support ticket** | a one-word classification |
| **Break it** | an LLM error on purpose |

Above each answer you get its `trace.id` with a **Copy** button, and under it a thumbs
up / thumbs down. A built-in traffic generator also sends a request every 20 seconds, so
there is data even if you do not click ([More traffic](#more-traffic) says how to change
its pace).

The model is tiny and sometimes wrong. That is useful: go and find the wrong answers in
New Relic.

### The two status lines under the path

You never need to read container logs to know where you stand. The page tells you:

| Line | Meaning |
|---|---|
| **Reporting to New Relic (EU or US region)** | the services are connected with your key. The names to look for are the ones shown under each hop of the path |
| **Reporting to New Relic, except the orchestrator.** followed by a reason | the two New Relic agents are fine; the reason says why the OpenTelemetry hop cannot send |
| **Not reporting to New Relic.** followed by a reason | the reason says what to fix: wrong kind of key, key incomplete, or New Relic unreachable from your machine |
| **Traces start at the web app for now.** | normal during the first minute of the very first start. New Relic creates the browser application when your first page view arrives; the lab then switches browser tracing on by itself and **the page reloads itself**. Everything works meanwhile |
| **Traces start in your browser.** | you are there: every click is now one trace from the browser, through web, orchestrator and agent, to the model |

## 5. Find it in New Relic

What a click produced reaches New Relic in two steps. The transaction and the LLM events
(prompt, answer, tokens) are there about 15 seconds later. The distributed trace, which is
assembled from every hop, is searchable a little over two minutes after the click. The names
below come with your prefix, if you set one.

**The distributed trace**

1. Copy the `trace.id` shown above an answer (the **Copy** button).
2. **All capabilities > APM & services > ai-workshop-web > Distributed tracing** (or the
   global **Traces** page) and search for `trace.id = <what you copied>`.
3. Open it. One click, on one timeline:
   the browser request, `ai-workshop-web`, `ai-workshop-orchestrator`, `ai-workshop-agent`,
   and inside the agent the LLM call(s) to the model (plus the tool or embedding call
   for the actions that have one).

**The OpenTelemetry hop**

In that trace, two spans belong to `ai-workshop-orchestrator`: the request it received and the
call it made to the agent. They are the only ones that did not come from a New Relic
agent. Click one and look at its attributes:

- `instrumentation.provider = opentelemetry`, `telemetry.sdk.name`, `otel.library.name`:
  where the span came from;
- `workshop.orchestrator.agent`, `workshop.orchestrator.reason`, `workshop.request.kind`: which
  agent it chose and why, added by three lines of OpenTelemetry code in `app/orchestrator.py`.

`ai-workshop-orchestrator` is also listed with your other services, next to the two New Relic
applications, with its own response time, throughput and errors. On a first start it takes
about four minutes to appear in that list, a little after its spans are already in the trace.

**The AI side**

1. **All capabilities > AI monitoring > AI entities**: `ai-workshop-agent` is listed.
2. Open it, then **AI responses**: one row per LLM answer, with the prompt, the answer,
   tokens, model and feedback.
3. Click a response to jump to its trace.

## 6. Try these queries

Open the query builder (**Query your data**, bottom of the left menu) and paste.

Sharing the account with other attendees? These queries read everyone's data. To see only
yours, add your prefix as a filter: `WHERE entity.name LIKE 'jd-%'` on the `Span` queries,
`WHERE appName LIKE 'jd-%'` on the others (put it right after the `SELECT` part, or join it
to an existing `WHERE` with `AND`).

Everything one click touched (replace the id):

```sql
FROM Span SELECT count(*) WHERE trace.id = 'PASTE-A-TRACE-ID' FACET entity.name, name SINCE 1 hour ago LIMIT 50
```

How many LLM calls, and how slow, per kind of request:

```sql
FROM LlmChatCompletionSummary SELECT count(*), average(duration) FACET llm.scenario SINCE 30 minutes ago
```

Tokens used over time (this is what a hosted model would bill):

```sql
FROM LlmChatCompletionSummary SELECT sum(response.usage.prompt_tokens) AS 'prompt tokens', sum(response.usage.completion_tokens) AS 'completion tokens' SINCE 30 minutes ago TIMESERIES
```

Read the actual prompts and answers:

```sql
FROM LlmChatCompletionMessage SELECT role, content, trace_id WHERE role != 'system' SINCE 30 minutes ago LIMIT 20
```

Time to first token on streamed answers:

```sql
FROM LlmChatCompletionSummary SELECT average(time_to_first_token), percentile(duration, 95) WHERE llm.scenario = 'stream' SINCE 30 minutes ago TIMESERIES
```

Where the time of a request goes, hop by hop (works for New Relic agents and for
OpenTelemetry alike):

```sql
FROM Span SELECT count(*), average(duration.ms) WHERE nr.entryPoint IS TRUE OR span.kind = 'server' FACET entity.name, instrumentation.provider SINCE 30 minutes ago
```

Which spans of one click came from OpenTelemetry (replace the id):

```sql
FROM Span SELECT count(*) WHERE trace.id = 'PASTE-A-TRACE-ID' FACET entity.name, instrumentation.provider SINCE 1 hour ago
```

What the orchestrator decided:

```sql
FROM Span SELECT count(*) WHERE workshop.orchestrator.agent IS NOT NULL FACET workshop.orchestrator.agent, workshop.orchestrator.reason, workshop.request.kind SINCE 30 minutes ago
```

LLM errors, and what users thought of the answers:

```sql
FROM TransactionError SELECT count(*) FACET appName, error.class, error.message SINCE 30 minutes ago
```

```sql
FROM LlmFeedbackMessage SELECT count(*) FACET rating SINCE 30 minutes ago
```

### A ready-made dashboard

If you would rather look than type queries: [`dashboards/ai-workshop-dashboard.json`](dashboards/) is a dashboard built for this
lab, with three pages (LLM calls, one click as a trace, requests with their prompts, answers and feedback). Put your account id
in the file with one command and paste it into **Dashboards › Import dashboard**; the steps are in
[`dashboards/README.md`](dashboards/README.md).

## 7. Exercises

1. Type your own question in **Chat**. Find that exact prompt in New Relic, then open its
   trace. Which of the five hops took the longest?
2. Click **Look up an order**. How many LLM calls did that one click make? Why?
3. Click **Break it** a few times. Where does the error show up: in `web`, in `orchestrator`,
   in `agent`? Which different errors can the model return?
4. Give an answer a thumbs down. Find the feedback, then the trace it belongs to.
5. Click **Rate a support ticket** until the model gets one wrong. Find it in New Relic
   without looking at the page.
6. Add `STREAM_INCLUDE_USAGE=false` to `.env`, run `docker compose up -d` again and send
   a streamed chat. What disappears from New Relic? (Hint: tokens.)
7. Open any trace. Without reading this page again: which service is the OpenTelemetry
   one, and which attribute tells you? What did the orchestrator decide for that request?

## More traffic

The `web` container has a built-in traffic generator, on by default. Every 20 seconds it
sends one request by itself: a chat, a streamed chat or one of the five actions, picked
at random. About one request in twenty is **Break it**, and some answers get a thumbs up
or down. Its traces start at `web`: there is no browser in them.

Change it with these lines in `.env`, then run `docker compose up -d` again:

| Line in `.env` | Effect |
|---|---|
| `LOADGEN_INTERVAL_SECONDS=5` | one request every 5 seconds (default 20) |
| `LOADGEN_MAX_REQUESTS=200` | stop after 200 requests (default 0: never stop) |
| `LOADGEN_ENABLED=false` | no generated traffic |

For a burst of your own, call the address the buttons use. macOS / Linux:

```bash
for i in $(seq 1 10); do
  for a in summarize_incident order_status ask_docs ticket_sentiment; do
    curl -s -o /dev/null -X POST http://localhost:8010/api/action \
      -H 'Content-Type: application/json' -d "{\"action\":\"$a\"}"
  done
done
```

Windows (PowerShell):

```powershell
$actions = "summarize_incident", "order_status", "ask_docs", "ticket_sentiment"
1..10 | ForEach-Object {
  foreach ($a in $actions) {
    Invoke-RestMethod -Method Post -Uri http://localhost:8010/api/action `
      -ContentType "application/json" -Body (@{ action = $a } | ConvertTo-Json) | Out-Null
  }
}
```

Add `break_it` to the list for errors. These traces start at `web` too.

The model answers one request at a time, so extra requests wait in a queue. Measured on a
2-CPU machine: an action takes about 2 seconds on average (0.4 to 4.6), and 12 sent at
the same moment were all answered, the last one after 21 seconds. An interval of 3 to 5
seconds keeps up. Where time-outs begin under a longer queue was not measured; the agent
waits up to 120 seconds for the model.

### Turn the generated traffic off

The setting is `LOADGEN_ENABLED=false` in `.env`. Open `.env` and add the line (or change
it if it is there), or append it from the lab folder:

```bash
echo 'LOADGEN_ENABLED=false' >> .env          # macOS / Linux
```

```powershell
Add-Content .env "LOADGEN_ENABLED=false"      # Windows (PowerShell)
```

- **Before the first start:** set it, then `docker compose up -d --wait` as usual. The lab
  starts without generated traffic; only your own clicks produce data.
- **On a lab that is already running:** set it, then run `docker compose up -d`. Compose
  recreates only `web`; the model, the agent and the orchestrator keep running. The page is
  back in about ten seconds: reload it. The two status lines come back by themselves
  (measured: connected and "Traces start in your browser" again 9 to 12 seconds after the
  command, on an app New Relic already knows).
- **To switch it back on:** remove the line (or set `true`) and run `docker compose up -d` again.
- **To let it stop by itself:** `LOADGEN_MAX_REQUESTS=50` stops it after 50 requests; the
  buttons keep working.

There is no switch inside the running container. The generator is part of the `web`
application and reads these settings when `web` starts, so stopping it from a shell in the
container would mean stopping the web app itself. Restarting `web` with the setting off, as
above, is the way.

## How the instrumentation works

**`web` and `agent`: the New Relic agent.** There is no tracing code in these two apps.
Look at `app/Dockerfile`: both are started with `newrelic-admin run-program`, and the
New Relic Python agent does the rest:

- it traces the incoming request of each app;
- in `web`, it adds the W3C trace headers (`traceparent`, `tracestate`) to the outgoing
  call, which is how the next service ends up in the same trace;
- in `web`, it inserts the New Relic browser agent into the HTML page, which is how the
  trace can start in your browser;
- in `agent`, it hooks the OpenAI SDK, which is where the AI monitoring events
  (prompts, answers, tokens) come from.

Everything else is configuration, in `docker-compose.yml`:

| Setting | Why |
|---|---|
| `NEW_RELIC_DISTRIBUTED_TRACING_ENABLED=true` | link browser, web, agent and the LLM call |
| `NEW_RELIC_AI_MONITORING_ENABLED=true` | turn AI monitoring on (agent) |
| `NEW_RELIC_AI_MONITORING_RECORD_CONTENT_ENABLED=true` | record prompts and answers (off by default) |
| `NEW_RELIC_CUSTOM_INSIGHTS_EVENTS_MAX_ATTRIBUTE_VALUE=4095` | do not cut long prompts at 255 characters |

**`orchestrator`: OpenTelemetry.** Same image, started with `opentelemetry-instrument` instead
(through `app/otel_start.py`, which only reads your region from the licence key, because
OpenTelemetry does not know New Relic's regions). The official OpenTelemetry Python
packages do the work:

- the FastAPI instrumentation makes a span for each request the orchestrator receives, and
  reads the `traceparent` header that `web` sent, so the span joins the trace;
- the httpx instrumentation makes a span for the call to `agent` and writes a new
  `traceparent` on it, so the agent's work continues the same trace;
- spans, metrics and logs go straight to New Relic's OTLP endpoint, with your licence
  key in the `api-key` header. There is no collector in between.

Its settings, also in `docker-compose.yml`, are standard OpenTelemetry variables:

| Setting | Why |
|---|---|
| `OTEL_SERVICE_NAME=ai-workshop-orchestrator` | the name of the service in New Relic (after your `APP_NAME_PREFIX`, if you set one) |
| `OTEL_PROPAGATORS=tracecontext` | W3C trace headers, the ones New Relic agents send and read |
| `OTEL_TRACES_SAMPLER=parentbased_always_on` | keep a trace when the caller kept it |
| `OTEL_EXPORTER_OTLP_PROTOCOL=http/protobuf`, `..._COMPRESSION=gzip` | what New Relic recommends for OTLP |
| `OTEL_ATTRIBUTE_VALUE_LENGTH_LIMIT=4095` | New Relic's attribute length limit |
| `OTEL_EXPORTER_OTLP_METRICS_TEMPORALITY_PREFERENCE=delta` | the metric form New Relic prefers |
| `OTEL_PYTHON_EXCLUDED_URLS=healthz,api/info` | health checks and status polls are not traces |

The code:

- `app/frontend.py`: the web app. Serves the page, forwards to the orchestrator.
- `app/orchestrator.py`: the orchestrator. The list of agents (one) is near the top; `_choose_agent()` is
  where the decision is made and written on the span.
- `app/otel_start.py`: starts the orchestrator under OpenTelemetry (region from the key).
- `app/agent.py`: the agent. The list of default actions is near the top.
- `app/llm_openai.py`: how the agent talks to the model. It is the OpenAI SDK with
  `base_url` pointed at the `llm` container. Swap the URL for a real OpenAI endpoint and
  the same telemetry arrives.

About the model in New Relic: the `llm` container runs llama.cpp, which has no New Relic
agent in it. You see the model through the agent's SDK calls (the LLM spans and events,
with `request.model = qwen3-0.6b`), not as a separate entity. New Relic labels the vendor
`openai` because the calls go through the OpenAI SDK.

## Stop and clean up

```bash
docker compose down            # stop
docker compose down --rmi all  # stop and delete the images
```

## It does not work

| Symptom | Fix |
|---|---|
| `Put your New Relic licence key in the .env file` | `.env` is missing, or the key line is empty. On Windows, check the file is called `.env` and not `.env.txt` |
| My services have the wrong name in New Relic, or I want to change the prefix | edit `APP_NAME_PREFIX` in `.env` and run `docker compose up -d` again. New Relic lists the new names as new services; the old ones simply stop reporting. A prefix without a separator gives `jdai-workshop-web`: end it with `-` |
| `Cannot connect to the Docker daemon` / `docker: command not found` | start Docker Desktop and wait until it says it is running |
| `Cannot connect to the Docker daemon at unix://.../.docker/run/docker.sock` on a Mac with Colima | `docker` is still pointed at Docker Desktop. Run `colima status` (and `colima start --cpu 4 --memory 4` if it is not running), then `docker context use colima`; `docker ps` should now print a table. If the error stays, run `export DOCKER_HOST="unix://$HOME/.colima/default/docker.sock"` in that terminal |
| `port is already allocated` | add `APP_PORT=8011` to `.env`, run `docker compose up -d`, open <http://localhost:8011> |
| The page opens, but the names under each hop are not yours, or your clicks never show up in your account | another program on your machine already listens on the lab's port (typical on a Mac with Colima, which does not report the clash). `lsof -nP -iTCP:8010 -sTCP:LISTEN` shows it; stop it and run `docker compose up -d --force-recreate web`, or set `APP_PORT=8011` in `.env`, run `docker compose up -d` and open <http://localhost:8011> |
| App runs, nothing in New Relic after 5 minutes | wrong key type (it must be **INGEST - LICENSE**, ending in `NRAL`), or a company proxy / VPN blocks `collector.newrelic.com` / `collector.eu01.nr-data.net` on port 443. Run `docker compose logs web` and look for `Reporting to:` |
| The trace has `web` and `agent` but no `orchestrator` | the OpenTelemetry endpoint is blocked (`otlp.nr-data.net` / `otlp.eu01.nr-data.net`, port 443) while the agents' endpoint is not. `docker compose run --rm --no-deps -e NEW_RELIC_LOG_LEVEL=error web python preflight.py` tells you; `docker compose logs orchestrator` shows the export errors |
| The page says **Not reporting to New Relic** | do what the line says. To check again without starting everything: `docker compose run --rm --no-deps -e NEW_RELIC_LOG_LEVEL=error web python preflight.py` |
| The page stays on **Traces start at the web app** for more than 5 minutes | an ad blocker or tracking protection is probably stopping the New Relic browser agent: switch it off for `localhost` and reload. If the line tells you to, run `docker compose restart web` |
| The trace has no browser part | it was made before the page said **Traces start in your browser**, or by the traffic generator (which has no browser). Click again and use the new `trace.id` |
| Answers are slow | it is a CPU-only model; give Docker more CPUs in Docker Desktop > Settings > Resources (Colima: `colima stop`, then `colima start --cpu 4 --memory 4`) |

## Optional extras

- **Check your key and network before starting** (four lines of plain-words output; the
  `-e NEW_RELIC_LOG_LEVEL=error` part only keeps the agent's own log lines out of it):
  `docker compose run --rm --no-deps -e NEW_RELIC_LOG_LEVEL=error web python preflight.py`
- **Download the images ahead of time** (about 550 MB, no key needed), for example the day
  before on a good network:
  `docker pull ghcr.io/kiukairor/nr-ai-workshop-llm:latest` and
  `docker pull ghcr.io/kiukairor/nr-ai-workshop-app:latest`
- **Build the images yourself.** Everything that runs is in this repository: `app/` is the
  three apps (one image), `llm/` packages the model server.
  `docker compose -f docker-compose.yml -f docker-compose.build.yml up -d --build`
  (the `llm` build downloads the model, about 400 MB, from Hugging Face).
- **Use Gemini instead of the local model.** See `docker-compose.gemini.yml`. You need
  your own Gemini API key, and this path has **not been tested with a valid key**.

## Licence

This repository is MIT-licensed (see `LICENSE`). The images bundle third-party software and
model weights under their own licences: see `NOTICE.md` and `llm/licenses/`.

# New Relic AI monitoring workshop

See what an AI application really does, in your own New Relic account: every prompt,
answer, token, latency, error and piece of user feedback, **and the whole path of one
click as a single distributed trace**. A free account is enough.

You run three small containers on your laptop:

```
 your browser ──> web ──> agent ──> llm
                   │        │
                   └────────┴──> New Relic (your account)
```

| Container | What it is | In New Relic |
|---|---|---|
| `web` | the entry point: a tiny Python app that serves the page and passes your requests on | application `ai-workshop-web`, plus a browser application of the same name |
| `agent` | a tiny Python app that carries out chats and *default actions* with the model | application `ai-workshop-agent` (this is the AI app) |
| `llm` | Qwen3-0.6B, a small open model running on your CPU. No API key, nothing leaves your laptop | not an application of its own: it appears as the LLM calls made by `agent` |

## What you need

- Docker Desktop on Windows or macOS (Intel or Apple Silicon), or Docker Engine with
  Compose v2 on Linux
- Git
- About 550 MB of download and 2 GB of free memory for Docker (measured: the three
  containers use about 1 GB)
- A New Relic account

## 1. New Relic account and licence key

1. Create an account at <https://newrelic.com/signup> and pick a data region (US or EU;
   both work, there is nothing to configure later).
2. In New Relic, click your name (bottom left) > **API keys**.
3. Find the key of type **INGEST - LICENSE**, click **...** > **Copy key**. It is 40
   characters and ends with `NRAL`. (A key starting with `NRAK-` is the wrong one.)

## 2. Get the lab and add your key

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

Paste your key right after `NEW_RELIC_LICENSE_KEY=` (no quotes, no spaces), save, close.
Nothing else needs to be filled in.

## 3. Start it

Docker Desktop must be running. Then, in the same folder:

```bash
docker compose up -d --wait
```

The first run downloads two images (about 550 MB). When the command returns, the three
containers are healthy: open <http://localhost:8010>.

Then wait about a minute, until the second status line at the top of the page says
**Traces start in your browser** (it switches by itself). That is all.

## 4. Use the page

There are two tabs.

**Chat**: type anything and send it. The web app passes it to the agent, the agent asks
the model. Tick *stream the answer* to get it token by token.

**Default actions**: the page only sends the *name* of an action. The agent knows what
each one means and uses the model to do it:

| Action | What the agent does |
|---|---|
| **Summarise an incident** | one completion over an incident timeline |
| **Look up an order** | tool call: the model asks for `get_order_status`, the agent runs it, the model answers (two LLM calls) |
| **Ask the docs** | RAG: an embedding call, a lookup in a tiny knowledge base, then a completion |
| **Rate a support ticket** | a one-word classification |
| **Break it** | an LLM error on purpose |

Under each answer you get the `trace.id` and a thumbs up / thumbs down. A built-in
traffic generator also sends a request every 20 seconds, so there is data even if you
do not click.

The model is tiny and sometimes wrong. That is useful: go and find the wrong answers in
New Relic.

### The two status lines at the top of the page

You never need to read container logs to know where you stand. The page tells you:

| Line | Meaning |
|---|---|
| **Reporting to New Relic (EU or US region)** | both apps are connected with your key |
| **Not reporting to New Relic.** followed by a reason | the reason says what to fix: wrong kind of key, key incomplete, or New Relic unreachable from your machine |
| **Traces start at the web app for now.** | normal during the first minute of the very first start. New Relic creates the browser application when your first page view arrives; the lab then switches browser tracing on by itself and **the page reloads itself**. Everything works meanwhile |
| **Traces start in your browser.** | you are there: every click is now one trace from the browser to the model |

## 5. Find it in New Relic

Give it a moment: LLM events show up within about 30 seconds, **traces take 2 to 3
minutes**.

**The distributed trace**

1. Copy the `trace.id` shown under an answer.
2. **All capabilities > APM & services > ai-workshop-web > Distributed tracing** (or the
   global **Traces** page) and search for `trace.id = <what you copied>`.
3. Open it. One click, on one timeline:
   the browser request, `ai-workshop-web`, the call to `ai-workshop-agent`, and inside
   the agent the LLM call(s) to the model (plus the tool or embedding call for the
   actions that have one).

**The AI side**

1. **All capabilities > AI monitoring > AI entities**: `ai-workshop-agent` is listed.
2. Open it, then **AI responses**: one row per LLM answer, with the prompt, the answer,
   tokens, model and feedback.
3. Click a response to jump to its trace.

## 6. Try these queries

Open the query builder (**Query your data**, bottom of the left menu) and paste.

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

Where the time of a request goes, hop by hop:

```sql
FROM Transaction SELECT average(duration) FACET appName, name SINCE 30 minutes ago
```

LLM errors, and what users thought of the answers:

```sql
FROM TransactionError SELECT count(*) FACET appName, error.class, error.message SINCE 30 minutes ago
```

```sql
FROM LlmFeedbackMessage SELECT count(*) FACET rating SINCE 30 minutes ago
```

## 7. Exercises

1. Type your own question in **Chat**. Find that exact prompt in New Relic, then open its
   trace. Which of the four hops took the longest?
2. Click **Look up an order**. How many LLM calls did that one click make? Why?
3. Click **Break it** a few times. Where does the error show up: in `web`, in `agent`,
   or both? Which different errors can the model return?
4. Give an answer a thumbs down. Find the feedback, then the trace it belongs to.
5. Click **Rate a support ticket** until the model gets one wrong. Find it in New Relic
   without looking at the page.
6. Add `STREAM_INCLUDE_USAGE=false` to `.env`, run `docker compose up -d` again and send
   a streamed chat. What disappears from New Relic? (Hint: tokens.)

## How the instrumentation works

There is no tracing code in the two apps. Look at `app/Dockerfile`: both are started
with `newrelic-admin run-program`, and the New Relic Python agent does the rest:

- it traces the incoming request of each app;
- in `web`, it adds trace headers to the outgoing call to `agent`, which is how the two
  apps end up in one trace;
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

The code:

- `app/frontend.py`: the web app. Serves the page, forwards to the agent.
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
| `Cannot connect to the Docker daemon` / `docker: command not found` | start Docker Desktop and wait until it says it is running |
| `port is already allocated` | add `APP_PORT=8011` to `.env`, run `docker compose up -d`, open <http://localhost:8011> |
| App runs, nothing in New Relic after 5 minutes | wrong key type (it must be **INGEST - LICENSE**, ending in `NRAL`), or a company proxy / VPN blocks `collector.newrelic.com` / `collector.eu01.nr-data.net` on port 443. Run `docker compose logs web` and look for `Reporting to:` |
| The page says **Not reporting to New Relic** | do what the line says. To check again without starting everything: `docker compose run --rm --no-deps web python preflight.py` |
| The page stays on **Traces start at the web app** for more than 5 minutes | an ad blocker or tracking protection is probably stopping the New Relic browser agent: switch it off for `localhost` and reload. If the line tells you to, run `docker compose restart web` |
| The trace has no browser part | it was made before the page said **Traces start in your browser**, or by the traffic generator (which has no browser). Click again and use the new `trace.id` |
| Answers are slow | it is a CPU-only model; give Docker more CPUs in Docker Desktop > Settings > Resources |

## Optional extras

- **Check your key and network before starting** (three lines of plain-words output):
  `docker compose run --rm --no-deps web python preflight.py`
- **Build the images yourself.** Everything that runs is in this repository: `app/` is the
  two apps, `llm/` packages the model server.
  `docker compose -f docker-compose.yml -f docker-compose.build.yml up -d --build`
  (the `llm` build downloads the model, about 400 MB, from Hugging Face).
- **Use Gemini instead of the local model.** See `docker-compose.gemini.yml`. You need
  your own Gemini API key, and this path has **not been tested with a valid key**.

## Licence

This repository is MIT-licensed (see `LICENSE`). The images bundle third-party software and
model weights under their own licences: see `NOTICE.md` and `llm/licenses/`.

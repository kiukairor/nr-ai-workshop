# New Relic AI monitoring workshop

See what an AI application really does: every prompt, answer, token, latency, error and
piece of user feedback, in your own New Relic account. A free account is enough.

You run one small app, and it can talk to two models:

| Path | Model | You need | Where |
|---|---|---|---|
| **A** (start here) | Qwen2.5-0.5B, a tiny model running on your laptop | Docker, nothing else | <http://localhost:8000> |
| **B** | Gemini, Google's hosted model | the API key the facilitator hands out | <http://localhost:8001> |

Same app, same buttons, so you can compare the two models side by side in New Relic.

```
 browser ──> app (Python, FastAPI, official LLM SDK + New Relic agent) ──> the model
                              │
                              └──> New Relic (your account)
```

## What you need

- Docker Desktop (Windows, macOS Intel or Apple Silicon) or Docker Engine with Compose v2 on Linux
- About 640 MB of download and 2 GB of free RAM for Docker
- A New Relic account

## 1. New Relic account and licence key

1. Create an account at <https://newrelic.com/signup> and pick a data region (US or EU;
   both work, nothing to configure later).
2. In New Relic, click your name (bottom left) > **API keys**.
3. Find the key of type **INGEST - LICENSE**, click **...** > **Copy key**. It is 40
   characters and ends with `NRAL`. (A key starting with `NRAK-` is the wrong one.)

## 2. Get the lab

```bash
git clone https://github.com/kiukairor/nr-ai-workshop.git && cd nr-ai-workshop
cp .env.example .env
```

Open `.env` and paste your key after `NEW_RELIC_LICENSE_KEY=`. Leave the rest as it is.

## 3. Path A: start with the local model (default, no other key)

```bash
docker compose up -d
```

The first run downloads the two images. Then open <http://localhost:8000>.

To watch it start: `docker compose logs -f app` (Ctrl+C when you see
`load generator started`).

Nothing leaves your laptop except telemetry to your own New Relic account. The model is
tiny, CPU-only, and sometimes wrong. That is useful: go and find the wrong answers in
New Relic.

## 4. Use the app

| Button | What happens |
|---|---|
| **Chat** | one chat completion |
| **Streaming** | the answer arrives token by token |
| **RAG** | an embedding call, a lookup in a tiny knowledge base, then a completion |
| **Tool call** | the model asks to run `get_order_status`, the app runs it, the model answers |
| **Break it** | an LLM error on purpose (prompt too long or unknown model, timeout, bad parameter) |

Under each answer you get the `trace.id` and a thumbs up / thumbs down. A built-in
traffic generator also sends requests on its own, so there is data even if you do not
click.

## 5. Find it in New Relic

1. **All capabilities > AI monitoring > AI entities**. Your app (`ai-workshop-app`) is listed.
2. Open it, then **AI responses**: one row per LLM answer, with the prompt, the answer,
   tokens, model and feedback.
3. Click a response to open its **trace**: the web request, the tool or embedding call and
   the completions on one timeline.

LLM events show up within about 30 seconds. **Traces take 2 to 3 minutes** to appear;
that is normal.

## 6. Path B: Gemini

When the facilitator gives you the Gemini key, put it in `.env`:

```ini
GEMINI_API_KEY=the-key-you-were-given
```

then:

```bash
docker compose up -d
```

A second copy of the app starts on <http://localhost:8001>, talking to Gemini. The local
one keeps running on port 8000. In New Relic a second entity appears,
`ai-workshop-app-gemini`: open **AI monitoring > Compare models** to put Qwen and Gemini
next to each other.

**Gemini only, without the local model** (nothing big to download: the 570 MB model image
is never pulled). If path A is already running, stop it first with `docker compose down`.
Then, in `.env`, set the key and change one more line:

```ini
GEMINI_API_KEY=the-key-you-were-given
COMPOSE_PROFILES=gemini-on
```

then `docker compose up -d` and open <http://localhost:8001>.

Two things to know about the shared key:

- **Do not type anything personal or confidential** into the Gemini app. It is a shared
  workshop key.
- Everybody draws on the same quota. If the app answers `429 RESOURCE_EXHAUSTED`, the
  room has hit the limit: wait a minute. (And look at how that error appears in New Relic.)

The traffic generator of the Gemini app is deliberately slow (one request a minute) and
stops by itself after 15 requests.

## 7. Try these queries

Open the query builder (**Query your data**, bottom of the left menu) and paste:

How many LLM calls, and how slow, per kind of request:

```sql
FROM LlmChatCompletionSummary SELECT count(*), average(duration) FACET llm.scenario SINCE 30 minutes ago
```

Which vendor and model answered, how fast, with how many tokens (path A against path B):

```sql
FROM LlmChatCompletionSummary SELECT count(*), average(duration), average(response.usage.total_tokens) FACET vendor, request.model SINCE 30 minutes ago
```

Tokens used over time (this is what a hosted model bills):

```sql
FROM LlmChatCompletionSummary SELECT sum(response.usage.prompt_tokens) AS 'prompt tokens', sum(response.usage.completion_tokens) AS 'completion tokens' SINCE 30 minutes ago TIMESERIES
```

Read the actual prompts and answers:

```sql
FROM LlmChatCompletionMessage SELECT role, content, vendor, trace_id WHERE role != 'system' SINCE 30 minutes ago LIMIT 20
```

Time to first token on streaming calls:

```sql
FROM LlmChatCompletionSummary SELECT average(time_to_first_token), percentile(duration, 95) WHERE llm.scenario = 'stream' FACET request.model SINCE 30 minutes ago TIMESERIES
```

LLM errors, and what users thought of the answers:

```sql
FROM TransactionError SELECT count(*) FACET appName, error.class, error.message SINCE 30 minutes ago
```

```sql
FROM LlmFeedbackMessage SELECT count(*) FACET rating SINCE 30 minutes ago
```

## 8. Exercises

1. Type your own question in **Chat**. Find that exact prompt in New Relic.
2. Click **Break it** a few times. Which different errors can each model return?
3. Give an answer a thumbs down. Find the feedback, then open the trace it belongs to.
4. Ask **Tool call** about order `1002`. How many LLM calls did that one request make? Why?
5. Ask both models the same question (ports 8000 and 8001). Which is faster? Which uses
   more tokens? Which one is right?
6. Path A only: add `STREAM_INCLUDE_USAGE=false` to `.env`, run `docker compose up -d` again and
   use **Streaming**. What disappears from New Relic? (Hint: tokens.)

## How the instrumentation works

There is no tracing code in the app. Look at `app/Dockerfile`: the app is started with
`newrelic-admin run-program`, and the New Relic agent hooks the LLM SDKs. Everything else
is configuration, in `docker-compose.yml`:

| Setting | Why |
|---|---|
| `NEW_RELIC_AI_MONITORING_ENABLED=true` | turn AI monitoring on |
| `NEW_RELIC_AI_MONITORING_RECORD_CONTENT_ENABLED=true` | record prompts and answers (off by default) |
| `NEW_RELIC_DISTRIBUTED_TRACING_ENABLED=true` | link the LLM calls to the web request |
| `NEW_RELIC_CUSTOM_INSIGHTS_EVENTS_MAX_ATTRIBUTE_VALUE=4095` | do not cut long prompts at 255 characters |

The code that talks to the models:

- `app/llm_openai.py`: path A. The OpenAI SDK, with `base_url` pointed at the Qwen
  container. Swap the URL for a real OpenAI endpoint and the same telemetry arrives.
- `app/llm_gemini.py`: path B. Google's Gen AI SDK (`google-genai`).

## Stop and clean up

```bash
docker compose down            # stop
docker compose down --rmi all  # stop and delete the images
```

## Build the images yourself (optional)

Everything that runs is in this repository: `app/` is the application, `llm/` packages the
model server. To build both locally instead of pulling them:

```bash
docker compose -f docker-compose.yml -f docker-compose.build.yml up -d --build
```

The `llm` build downloads the Qwen model (about 490 MB) from Hugging Face.

## It does not work

| Symptom | Fix |
|---|---|
| `Put your New Relic licence key in the .env file` | `.env` is missing or the key line is empty |
| Nothing on port 8001 | `GEMINI_API_KEY=` is still empty in `.env`, or you did not run `docker compose up -d` after saving |
| Gemini answers `API key not valid` | the key was pasted with a space, a quote or a missing character |
| Gemini answers `429 RESOURCE_EXHAUSTED` | the shared quota is used up for this minute; wait and retry |
| App runs, nothing in New Relic after 5 minutes | wrong key type (it must be **INGEST - LICENSE**, ending in `NRAL`), or a company proxy blocks `collector.newrelic.com` / `collector.eu01.nr-data.net` on port 443. Run `docker compose logs app` and look for `Reporting to:` |
| `port is already allocated` | add `APP_PORT=8010` (or `APP_GEMINI_PORT=8011`) to `.env` |
| Path A answers are slow | it is a CPU-only model; give Docker more CPUs in Docker Desktop > Settings > Resources |
| `docker compose down` leaves containers running | you changed `COMPOSE_PROFILES` while they were up. Stop everything with `docker compose --profile "*" down` |
| Nothing starts at all | the `COMPOSE_PROFILES=` line is missing from `.env`; copy it back from `.env.example` |

## Licence

This repository is MIT-licensed (see `LICENSE`). The images bundle third-party software and
model weights under their own licences: see `NOTICE.md` and `llm/licenses/`.

#!/usr/bin/env python3
"""Builds the two shareable dashboard files next to this script.

    python3 build.py                 write ai-workshop-dashboard.json and ai-evaluation-dashboard.json
    python3 build.py --check ACCOUNT_ID [--region eu|us] [--since "3 hours ago"]
                                     also run every tile's query once in that account and print the rows returned
                                     (needs a New Relic user key in the NEW_RELIC_USER_KEY environment variable)

The files use account id 0 as a placeholder. See README.md for how to import them.
Every tile filters on the lab's fixed service names ('...ai-workshop-web', '-orchestrator', '-agent'), whatever
prefix is in front, and on the dashboard variable {{svc}} ("Your services"), which is switched off by default
(= show everything) and can be switched on to keep only your own names in an account shared with other people.
"""
import json, os, re, sys, urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
ACCOUNT = 0  # placeholder, replaced on import (README.md)

AGENT = "appName LIKE '%ai-workshop-agent' AND appName IN ({{svc}})"
WEB = "appName LIKE '%ai-workshop-web' AND appName IN ({{svc}})"
LAB_SPANS = "entity.name LIKE '%ai-workshop-%' AND entity.name IN ({{svc}})"


def w(title, viz, query, col, row, width, height, **raw):
    cfg = {"nrqlQueries": [{"accountIds": [ACCOUNT], "query": " ".join(query.split())}],
           "platformOptions": {"ignoreTimeRange": False}}
    cfg.update(raw)
    return {"title": title, "layout": {"column": col, "row": row, "width": width, "height": height},
            "linkedEntityGuids": None, "visualization": {"id": "viz." + viz}, "rawConfiguration": cfg}


def md(text, col, row, width, height):
    return {"title": "", "layout": {"column": col, "row": row, "width": width, "height": height},
            "linkedEntityGuids": None, "visualization": {"id": "viz.markdown"},
            "rawConfiguration": {"text": text.strip()}}


VARIABLES = [{
    "name": "svc", "title": "Your services", "type": "NRQL", "isMultiSelection": True,
    "replacementStrategy": "STRING", "items": None, "defaultValues": [],
    "nrqlQuery": {"accountIds": [ACCOUNT],
                  "query": "SELECT uniques(entity.name) FROM Span WHERE entity.name LIKE '%ai-workshop-%' SINCE 1 day ago"},
    "options": {"excluded": True, "ignoreTimeRange": True, "showApplyAction": True},
}]


def price(name, title):
    return {"name": name, "title": title, "type": "STRING", "isMultiSelection": False, "replacementStrategy": "NUMBER",
            "items": None, "nrqlQuery": None, "defaultValues": [{"value": {"string": "0"}}],
            "options": {"excluded": False, "ignoreTimeRange": None}}


PRICES = [price("inputPrice", "What-if price, input (USD per 1M tokens)"),
          price("outputPrice", "What-if price, output (USD per 1M tokens)")]
COST = ("sum(response.usage.prompt_tokens) * {{inputPrice}} / 1000000 + "
        "sum(response.usage.completion_tokens) * {{outputPrice}} / 1000000")

# ----------------------------------------------------------------------------- page 1
P1 = [
    md("""
## AI workshop: LLM and agent overview

Everything on this dashboard comes from the workshop lab running on your laptop: the **agent** app and the model calls it makes.

- Names in New Relic carry your prefix: `<prefix>ai-workshop-web`, `-orchestrator`, `-agent`.
- Sharing the account with other people? Open **Your services** at the top, switch it on and tick your three names.
- No data? Widen the time picker, or click a few actions on http://localhost:8010. The lab also sends a request by itself every 20 seconds.
- The **Break it** action fails on purpose, so some errors are expected.
- The local model costs nothing. To see what the same traffic would cost on a hosted model, type two prices at the top.
""", 1, 1, 4, 4),
    w("LLM calls in the selected time", "billboard", f"""
        FROM LlmChatCompletionSummary SELECT count(*) AS 'LLM calls', percentage(count(*), WHERE error IS true) AS 'Failed %',
        median(duration) AS 'Median ms', percentile(duration, 95) AS 'ms', sum(response.usage.total_tokens) AS 'Tokens'
        WHERE {AGENT}""", 5, 1, 8, 2),
    w("LLM calls by kind of request", "line", f"""
        FROM LlmChatCompletionSummary SELECT count(*) WHERE {AGENT} FACET llm.scenario TIMESERIES""", 5, 3, 4, 2),
    w("How long the model takes (ms)", "line", f"""
        FROM LlmChatCompletionSummary SELECT median(duration) AS 'Median', percentile(duration, 95) AS 'Slowest 5% start at'
        WHERE {AGENT} TIMESERIES""", 9, 3, 4, 2),
    w("By kind of request: chat, streamed chat and each default action", "table", f"""
        FROM LlmChatCompletionSummary SELECT uniqueCount(trace_id) AS 'Requests', count(*) AS 'LLM calls',
        round(count(*) / uniqueCount(trace_id), 1) AS 'LLM calls per request',
        percentage(count(*), WHERE error IS true) AS 'Failed %', median(duration) AS 'Median ms', percentile(duration, 95) AS 'ms',
        average(response.usage.prompt_tokens) AS 'Tokens in (avg)', average(response.usage.completion_tokens) AS 'Tokens out (avg)',
        round(sum(response.usage.completion_tokens) / (sum(duration) / 1000), 1) AS 'Tokens out per second'
        WHERE {AGENT} FACET llm.scenario AS 'Kind of request' LIMIT 20""", 1, 5, 8, 3),
    w("How answers end", "pie", f"""
        FROM LlmChatCompletionSummary SELECT count(*) WHERE {AGENT}
        FACET if(error IS true, 'error', response.choices.finish_reason) AS 'Ended with' LIMIT 10""", 9, 5, 4, 3),
    w("Tokens in and out by kind of request", "bar", f"""
        FROM LlmChatCompletionSummary SELECT sum(response.usage.prompt_tokens) AS 'Tokens in', sum(response.usage.completion_tokens) AS 'Tokens out'
        WHERE {AGENT} FACET llm.scenario LIMIT 20""", 1, 8, 4, 3),
    w("What this traffic would cost on a hosted model: type two prices at the top (the local model is free)", "billboard", f"""
        FROM LlmChatCompletionSummary SELECT sum(response.usage.prompt_tokens) AS 'Tokens in', sum(response.usage.completion_tokens) AS 'Tokens out',
        {COST} AS 'USD at your prices' WHERE {AGENT}""", 5, 8, 4, 3),
    w("LLM calls per request: an agent stuck in a loop would show up here", "line", f"""
        FROM LlmChatCompletionSummary SELECT count(*) / uniqueCount(trace_id) AS 'LLM calls per request' WHERE {AGENT}
        FACET llm.scenario TIMESERIES""", 9, 8, 4, 3),
    w("Streamed chats: time to the first token (ms)", "billboard", f"""
        FROM LlmChatCompletionSummary SELECT count(*) AS 'Streamed chats', median(time_to_first_token) AS 'First token, median ms',
        median(duration) AS 'Whole answer, median ms' WHERE time_to_first_token IS NOT NULL AND {AGENT}""", 1, 11, 4, 3),
    w("Embeddings: the 'Ask the docs' action turns text into numbers first", "billboard", f"""
        FROM LlmEmbedding SELECT count(*) AS 'Embedding calls', average(duration) AS 'Average ms',
        sum(response.usage.total_tokens) AS 'Tokens' WHERE {AGENT}""", 5, 11, 4, 3),
    w("'Look up an order': the model first asks for a tool, then answers", "table", f"""
        FROM LlmChatCompletionSummary SELECT count(*) AS 'LLM calls', median(duration) AS 'Median ms',
        average(response.usage.prompt_tokens) AS 'Tokens in (avg)', average(response.usage.completion_tokens) AS 'Tokens out (avg)'
        WHERE llm.scenario = 'order_status' AND {AGENT}
        FACET if(response.choices.finish_reason = 'tool_calls', '1. asks for the tool get_order_status', '2. answers with the result') AS 'Step'
        LIMIT 5""", 1, 14, 8, 3),
    w("Times the agent ran the tool (span 'get_order_status')", "billboard", f"""
        FROM Span SELECT count(*) AS 'Tool runs', average(duration.ms) AS 'Average ms'
        WHERE name = 'Function/get_order_status' AND {LAB_SPANS}""", 9, 14, 4, 3),
    w("Models called", "table", f"""
        FROM LlmChatCompletionSummary, LlmEmbedding SELECT count(*) AS 'Calls' WHERE {AGENT}
        FACET request.model AS 'Model', eventType() AS 'Recorded as', vendor AS 'SDK seen by New Relic' LIMIT 10""", 9, 11, 4, 3),
]

# ----------------------------------------------------------------------------- page 2
P2 = [
    md("""
## One click, one trace

**browser → web → orchestrator → agent → model**

| Hop | Instrumented by |
|---|---|
| browser (the page) | New Relic browser agent |
| web | New Relic APM agent |
| orchestrator | **OpenTelemetry** |
| agent | New Relic APM agent |
| model | nothing: you see it as the agent's LLM calls |

To open one trace: copy a `trace.id` from the page or from the table below, then search it in **All capabilities › Traces**.
The browser row only shows for clicks made after the page says *Traces start in your browser*.
""", 1, 1, 4, 6),
    w("Time spent at each hop (ms), feedback clicks left out", "table", f"""
        FROM Span SELECT max(if(browserApp.name IS NOT NULL, 4, if(entity.name LIKE '%ai-workshop-web', 3,
        if(instrumentation.provider = 'opentelemetry', 2, if(name LIKE 'Llm/%', 0, 1))))) AS 'Hops still to go',
        count(*) AS 'Spans', median(duration.ms) AS 'Median ms', percentile(duration.ms, 95) AS 'ms'
        WHERE {LAB_SPANS}
        FACET CASES(
          WHERE browserApp.name IS NOT NULL AND name LIKE 'POST %' AND name NOT LIKE '%feedback' AS '1. browser (New Relic browser agent)',
          WHERE entity.name LIKE '%ai-workshop-web' AND name LIKE 'Function/frontend:%' AND name NOT LIKE '%feedback' AND name NOT LIKE '%index' AS '2. web (New Relic APM agent)',
          WHERE instrumentation.provider = 'opentelemetry' AND span.kind = 'server' AND name NOT LIKE '%feedback' AS '3. orchestrator (OpenTelemetry)',
          WHERE entity.name LIKE '%ai-workshop-agent' AND name LIKE 'Function/agent:%' AND name NOT LIKE '%feedback' AS '4. agent (New Relic APM agent)',
          WHERE name = 'Llm/completion/OpenAI/create' AS '5. model call (seen from the agent)') AS 'Hop'""", 5, 1, 8, 3),
    w("Who instruments what", "table", f"""
        FROM Span SELECT uniqueCount(trace.id) AS 'Traces', count(*) AS 'Spans' WHERE {LAB_SPANS}
        FACET entity.name AS 'Name in New Relic', if(instrumentation.provider = 'opentelemetry', 'OpenTelemetry',
        if(browserApp.name IS NOT NULL, 'New Relic browser agent', 'New Relic APM agent')) AS 'Instrumented by' LIMIT 40""",
      5, 4, 8, 3),
    w("Who sent the requests", "pie", f"""
        FROM Transaction SELECT count(*) WHERE name NOT LIKE '%feedback' AND name NOT LIKE '%index' AND {WEB}
        FACET if(request.headers.userAgent LIKE 'python-httpx%', 'The lab itself (traffic generator)', 'Your browser') AS 'Sent by'""",
      1, 7, 4, 3),
    w("Your clicks: how many traces start in the browser", "billboard", f"""
        FROM AjaxRequest SELECT count(*) AS 'Clicks seen by the browser agent',
        filter(count(*), WHERE trace.id IS NOT NULL) AS 'Traces started in the browser'
        WHERE (requestUrl LIKE '%/api/chat%' OR requestUrl LIKE '%/api/action%') AND {WEB}""", 5, 7, 4, 3),
    w("The page in your browser", "billboard", f"""
        FROM PageView SELECT count(*) AS 'Page loads', median(duration) AS 'Load time, median s' WHERE {WEB}""", 9, 7, 4, 3),
    w("Traces passing through each service", "line", f"""
        FROM Span SELECT uniqueCount(trace.id) WHERE {LAB_SPANS} FACET entity.name TIMESERIES""", 1, 10, 6, 3),
    w("What the orchestrator decided (attributes on its OpenTelemetry span)", "table", f"""
        FROM Span SELECT count(*) AS 'Requests', median(duration.ms) AS 'Median ms'
        WHERE instrumentation.provider = 'opentelemetry' AND span.kind = 'server' AND {LAB_SPANS}
        FACET workshop.request.kind AS 'Request', workshop.orchestrator.agent AS 'Agent chosen', workshop.orchestrator.reason AS 'Reason' LIMIT 20""",
      7, 10, 6, 3),
    w("Latest traces: 4 entities means it started in the browser, 3 means it started at the web app", "table", f"""
        FROM Span SELECT latest(timestamp) AS 'When', uniqueCount(entity.guid) AS 'Entities', count(*) AS 'Spans',
        max(duration.ms) AS 'Longest span ms' WHERE {LAB_SPANS} FACET trace.id LIMIT 30""", 1, 13, 12, 4),
]

# ----------------------------------------------------------------------------- page 3
P3 = [
    w("Latest LLM calls", "table", f"""
        FROM LlmChatCompletionSummary SELECT timestamp, llm.scenario AS 'Kind of request', response.model AS 'Model',
        response.usage.prompt_tokens AS 'Tokens in', response.usage.completion_tokens AS 'Tokens out', duration AS 'ms',
        time_to_first_token AS 'First token ms', response.choices.finish_reason AS 'Ended with', error AS 'Failed', trace_id
        WHERE {AGENT} LIMIT 50""", 1, 1, 12, 4),
    w("Latest prompts and answers (your own data, recorded because the lab switches content recording on)", "table", f"""
        FROM LlmChatCompletionMessage SELECT timestamp, llm.scenario AS 'Kind of request', role, content, trace_id
        WHERE role IN ('user', 'assistant', 'tool') AND {AGENT} LIMIT 60""", 1, 5, 12, 5),
    w("Thumbs up and down", "billboard", f"""
        FROM LlmFeedbackMessage SELECT filter(count(*), WHERE rating = 'thumbs_up') AS 'Thumbs up',
        filter(count(*), WHERE rating = 'thumbs_down') AS 'Thumbs down' WHERE {AGENT}""", 1, 10, 3, 3),
    w("Feedback by kind of request", "table", f"""
        FROM LlmFeedbackMessage JOIN (FROM LlmChatCompletionSummary SELECT latest(llm.scenario) AS scenario FACET trace_id LIMIT MAX) ON trace_id
        SELECT filter(count(*), WHERE rating = 'thumbs_up') AS 'Thumbs up', filter(count(*), WHERE rating = 'thumbs_down') AS 'Thumbs down'
        WHERE {AGENT} FACET scenario AS 'Kind of request' LIMIT 20""", 4, 10, 3, 3),
    w("Errors, with a trace to open ('Break it' fails on purpose)", "table", f"""
        FROM TransactionError SELECT count(*) AS 'Errors', latest(traceId) AS 'A trace.id to open', latest(error.message) AS 'Message'
        WHERE appName LIKE '%ai-workshop-%' AND appName IN ({{{{svc}}}})
        FACET error.class AS 'Error', error_mode AS 'Break it mode' LIMIT 20""", 7, 10, 6, 3),
    w("Requests that used the most tokens (with their what-if cost)", "table", f"""
        FROM LlmChatCompletionSummary SELECT sum(response.usage.total_tokens) AS 'Tokens', count(*) AS 'LLM calls',
        latest(llm.scenario) AS 'Kind of request', {COST} AS 'USD at your prices', latest(timestamp) AS 'When'
        WHERE {AGENT} FACET trace_id LIMIT 20""", 1, 13, 12, 4),
]

MAIN = {
    "name": "AI workshop: LLM and agent overview",
    "description": "For the New Relic AI monitoring workshop lab: LLM calls, tokens, the path of one click as a trace, prompts, answers, feedback and errors.",
    "permissions": "PUBLIC_READ_ONLY",
    "pages": [
        {"name": "LLM calls", "description": "What the agent asks the model, how long it takes and what it costs in tokens.", "widgets": P1},
        {"name": "One click, one trace", "description": "browser, web, orchestrator (OpenTelemetry), agent, model.", "widgets": P2},
        {"name": "Requests, answers, feedback", "description": "The latest calls with their prompts and answers, feedback and errors.", "widgets": P3},
    ],
    "variables": VARIABLES + PRICES,
}

# ----------------------------------------------------------------------------- optional: AI evaluation (preview)
EVAL_APP = "appName LIKE '%ai-workshop-agent' AND appName IN ({{svc}})"
PE = [
    md("""
## AI evaluation (preview)

Only useful if your account has **New Relic AI Evaluation** switched on: New Relic then asks a judge model to score a sample of your
prompts and answers a couple of minutes after the fact. A brand-new account does not have it, and every tile here stays empty.

Each row is one judgement: the evaluator (`metricName`), who wrote the text (`role`: user or assistant), a score from 0 to 1,
and PASSED or FAILED. Tiles group by evaluator, so new evaluators show up by themselves once someone enables them.
""", 1, 1, 4, 4),
    w("Evaluators producing results", "table", f"""
        FROM AiEvaluation SELECT count(*) AS 'Judgements', percentage(count(*), WHERE verdict = 'FAILED') AS 'Failed %',
        average(score) AS 'Average score' WHERE {EVAL_APP} FACET metricName AS 'Evaluator', role AS 'Text written by' LIMIT 40""", 5, 1, 8, 2),
    w("Answers failed by evaluator and model (%)", "bar", f"""
        FROM AiEvaluation SELECT percentage(count(*), WHERE verdict = 'FAILED') AS 'Failed %' WHERE role = 'assistant' AND {EVAL_APP}
        FACET metricName, responseModel LIMIT 40""", 5, 3, 4, 2),
    w("Requests failed by evaluator (%)", "bar", f"""
        FROM AiEvaluation SELECT percentage(count(*), WHERE verdict = 'FAILED') AS 'Failed %' WHERE role = 'user' AND {EVAL_APP}
        FACET metricName LIMIT 40""", 9, 3, 4, 2),
    w("Judgements over time", "line", f"""
        FROM AiEvaluation SELECT count(*) WHERE {EVAL_APP} FACET metricName, verdict TIMESERIES""", 1, 5, 6, 3),
    w("Average score over time (0 = fine, 1 = worst)", "line", f"""
        FROM AiEvaluation SELECT average(score) WHERE {EVAL_APP} FACET metricName, role TIMESERIES""", 7, 5, 6, 3),
    w("Latest failed judgements, with the trace to open", "table", f"""
        FROM AiEvaluation SELECT timestamp, metricName AS 'Evaluator', role AS 'Text written by', score, responseModel AS 'Model',
        evaluatorReason AS 'Why', sourceTraceId AS 'trace.id' WHERE verdict = 'FAILED' AND {EVAL_APP} LIMIT 50""", 1, 8, 12, 4),
]
EVAL = {
    "name": "AI workshop: AI evaluation (preview)",
    "description": "Optional companion to the AI workshop dashboard. Empty unless New Relic AI Evaluation is enabled in the account.",
    "permissions": "PUBLIC_READ_ONLY",
    "pages": [{"name": "AI evaluation", "description": "Judge-model scores of prompts and answers.", "widgets": PE}],
    "variables": [dict(VARIABLES[0], nrqlQuery={"accountIds": [ACCOUNT],
                  "query": "SELECT uniques(appName) FROM AiEvaluation WHERE appName LIKE '%ai-workshop-agent' SINCE 1 day ago"})],
}

FILES = {"ai-workshop-dashboard.json": MAIN, "ai-evaluation-dashboard.json": EVAL}


def nrql(account, region, key, q):
    url = "https://api.eu.newrelic.com/graphql" if region == "eu" else "https://api.newrelic.com/graphql"
    body = json.dumps({"query": "query($a:Int!,$q:Nrql!){actor{account(id:$a){nrql(query:$q,timeout:90){results}}}}",
                       "variables": {"a": account, "q": q}}).encode()
    req = urllib.request.Request(url, data=body, headers={"API-Key": key, "Content-Type": "application/json"})
    d = json.load(urllib.request.urlopen(req, timeout=120))
    if d.get("errors"):
        return None, json.dumps(d["errors"])[:300]
    return d["data"]["actor"]["account"]["nrql"]["results"], None


def check(account, region, since):
    key = os.environ.get("NEW_RELIC_USER_KEY", "").strip()
    if not key:
        sys.exit("set NEW_RELIC_USER_KEY to a user key (NRAK-...) of that account")
    bad = 0
    for fname, dash in FILES.items():
        print(f"\n{fname}")
        for page in dash["pages"]:
            print(f"  page: {page['name']}")
            for x in page["widgets"]:
                if x["visualization"]["id"] == "viz.markdown":
                    continue
                q = x["rawConfiguration"]["nrqlQueries"][0]["query"]
                # what the dashboard does while "Your services" is switched off: the condition becomes true
                q = re.sub(r"[\w.]+ IN \(\{\{svc\}\}\)", "true", q)
                q = q.replace("{{inputPrice}}", "0.25").replace("{{outputPrice}}", "2")
                q = re.sub(r" LIMIT ", f" SINCE {since} LIMIT ", q, count=1) if " LIMIT " in q and "TIMESERIES" not in q and "JOIN" not in q else q + f" SINCE {since}"
                rows, err = nrql(account, region, key, q)
                n = 0 if rows is None else len(rows)
                empty = err or n == 0 or all(all(v in (None, 0, 0.0) for k, v in r.items() if k not in ("facet",)) for r in rows) if not err else True
                bad += 1 if err else 0
                print(f"    {'ERROR' if err else ('empty' if empty else 'data'):<6} rows={n:<4} {x['visualization']['id'][4:]:<9} {x['title'][:88]}")
                if err:
                    print("           ", err)
    return bad


if __name__ == "__main__":
    for fname, dash in FILES.items():
        text = json.dumps(dash, indent=2)
        # keep the placeholder on one line, so one find-and-replace sets your account id everywhere
        text = re.sub(r'"accountIds": \[\s*0\s*\]', '"accountIds": [0]', text)
        open(os.path.join(HERE, fname), "w").write(text + "\n")
        tiles = sum(len(p["widgets"]) for p in dash["pages"])
        print(f"wrote {fname}: {len(dash['pages'])} page(s), {tiles} tiles")
    if "--check" in sys.argv:
        a = sys.argv
        acc = int(a[a.index("--check") + 1])
        region = a[a.index("--region") + 1] if "--region" in a else "eu"
        since = a[a.index("--since") + 1] if "--since" in a else "3 hours ago"
        sys.exit(1 if check(acc, region, since) else 0)

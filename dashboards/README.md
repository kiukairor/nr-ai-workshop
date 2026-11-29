# A ready-made dashboard for the lab

`ai-workshop-dashboard.json` is a New Relic dashboard built for this lab. Import it into your account and you get three pages:

| Page | What it shows |
|---|---|
| **LLM calls** | calls, failures, how long the model takes, tokens in and out, each kind of request side by side (chat, streamed chat, the five default actions), time to first token, embeddings, the tool call of "Look up an order", what the same traffic would cost on a hosted model |
| **One click, one trace** | time spent at each hop (browser, web, orchestrator, agent, model), which hop is instrumented by a New Relic agent and which by OpenTelemetry, how many of your clicks start their trace in the browser, the latest traces |
| **Requests, answers, feedback** | the latest LLM calls, the latest prompts and answers, thumbs up and down, errors with a trace to open, the requests that used the most tokens |

It only uses data the lab sends by itself, so every tile has data on a brand-new account once the lab has run for a few minutes.

## Import it

1. Find your **account id**: the number after `account=` in the address bar of New Relic, also shown on the **API keys** page where you copied your licence key.
2. Put it in the file. The file uses `0` as a placeholder, and New Relic refuses to import it until you replace it:

   macOS (copies the result to the clipboard):

   ```bash
   sed 's/"accountIds": \[0\]/"accountIds": [1234567]/g' dashboards/ai-workshop-dashboard.json | pbcopy
   ```

   Linux:

   ```bash
   sed 's/"accountIds": \[0\]/"accountIds": [1234567]/g' dashboards/ai-workshop-dashboard.json > my-dashboard.json
   ```

   Windows (PowerShell, copies the result to the clipboard):

   ```powershell
   (Get-Content dashboards\ai-workshop-dashboard.json -Raw).Replace('"accountIds": [0]', '"accountIds": [1234567]') | Set-Clipboard
   ```

   Use your own number in place of `1234567`.
3. In New Relic: **Dashboards › Import dashboard**, paste, choose your account and who may see it, **Import dashboard**.

## Things to know

- **Your prefix.** The tiles find the lab by the fixed part of its names (`...ai-workshop-web`, `-orchestrator`, `-agent`), so they work with any prefix. If you share the account with other people, open **Your services** at the top of the dashboard, switch it on and tick your three names: you then see only your own lab.
- **The time picker.** The dashboard follows it. If tiles are empty, widen it to cover the time your lab was running.
- **Cost.** The local model is free. Type a price per million input tokens and per million output tokens in the two boxes at the top to see what the same traffic would cost on a hosted model. Embedding calls are not counted.
- **Prompts and answers** are shown because the lab switches content recording on. It is your own data in your own account.
- **The browser row** on the second page only appears for clicks made after the page says "Traces start in your browser".

## The second file: AI evaluation (preview)

`ai-evaluation-dashboard.json` is optional. It is only useful if your account has New Relic AI Evaluation switched on, where New Relic asks a judge model to score a sample of your prompts and answers. A brand-new account does not have it, and every tile stays empty. Import it the same way.

## Changing the dashboards

`build.py` writes both files: edit the queries there and run `python3 build.py`. With a user key (`NRAK-...`) in `NEW_RELIC_USER_KEY`, `python3 build.py --check <account id>` also runs every tile's query once and says which return data (`--region us` for a US account).

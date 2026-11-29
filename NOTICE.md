# Notices

The files in this repository are released under the MIT licence (see `LICENSE`).

This is workshop material. It is not a product of New Relic, Alibaba Cloud, Google or
any other company named here; their names and marks belong to them.

## What the container images bundle

The repository itself contains no model weights and no third-party binaries. The two
container images built from it do:

**`nr-ai-workshop-llm`** (built from `llm/`)

| Component | What | Licence | Source |
|---|---|---|---|
| llama.cpp (`llama-server`) | inference runtime | MIT | https://github.com/ggml-org/llama.cpp |
| Qwen3-0.6B (GGUF, Q4_K_M) | chat model, Alibaba Cloud; 4-bit GGUF conversion by unsloth | Apache-2.0 | https://huggingface.co/Qwen/Qwen3-0.6B (weights), https://huggingface.co/unsloth/Qwen3-0.6B-GGUF (the file in the image) |
| all-MiniLM-L6-v2 (GGUF, Q8_0) | embedding model, sentence-transformers; GGUF conversion by second-state | Apache-2.0 | https://huggingface.co/second-state/All-MiniLM-L6-v2-Embedding-GGUF |
| Ubuntu 26.04 base image | operating system | various, see `/usr/share/doc/*/copyright` in the image | https://hub.docker.com/_/ubuntu |

The model weights are redistributed unmodified. The licence texts are in `llm/licenses/`
and inside the image under `/licenses`.

**`nr-ai-workshop-app`** (built from `app/`)

Python 3.12 (official `python:3.12-slim` image) and the packages pinned in
`app/requirements.txt`, each under its own licence: New Relic Python agent (Apache-2.0),
OpenAI Python SDK (Apache-2.0), Google Gen AI SDK (Apache-2.0), FastAPI (MIT),
Uvicorn (BSD-3-Clause), HTTPX (BSD-3-Clause), the OpenTelemetry Python SDK, OTLP exporter
and FastAPI / HTTPX instrumentations (Apache-2.0), and their dependencies.

The page's three typefaces are in `app/static/fonts/` and in the image, so the page
fetches nothing from the internet. They are the unmodified Latin files that Google Fonts
serves, each under the SIL Open Font License 1.1 (texts next to the files):

| Typeface | Copyright | Source |
|---|---|---|
| Archivo | 2020 The Archivo Project Authors | https://github.com/Omnibus-Type/Archivo |
| Inter Tight | 2022 The Inter Project Authors | https://github.com/rsms/inter-tight |
| Geist Mono | 2024 The Geist Project Authors | https://github.com/vercel/geist-font |

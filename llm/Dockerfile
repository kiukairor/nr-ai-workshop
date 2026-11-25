# syntax=docker/dockerfile:1.7
# Small CPU-only LLM with an OpenAI-compatible API, model weights baked in.
#   chat       : Qwen2.5-0.5B-Instruct (Apache-2.0)  -> :8080/v1/chat/completions
#   embeddings : all-MiniLM-L6-v2      (Apache-2.0)  -> :8081/v1/embeddings
# Runtime: llama.cpp server (MIT).
ARG LLAMA_TAG=server-b12679
FROM ghcr.io/ggml-org/llama.cpp:${LLAMA_TAG} AS llamacpp

# The upstream server image carries ~630 MB of ffmpeg / Mesa / LLVM that a
# CPU-only text model never loads. Copy just the server onto a clean base
# (same Ubuntu release as upstream, so the C++ runtime matches).
FROM ubuntu:26.04
RUN apt-get update \
 && apt-get install -y --no-install-recommends libgomp1 curl ca-certificates \
 && rm -rf /var/lib/apt/lists/* \
 && mkdir -p /models   # must exist before ADD: --chmod would otherwise hit the directory too
COPY --from=llamacpp /app /app
ENV LD_LIBRARY_PATH=/app
WORKDIR /app

ARG CHAT_REPO=Qwen/Qwen2.5-0.5B-Instruct-GGUF
ARG CHAT_REV=9217f5db79a29953eb74d5343926648285ec7e67
ARG CHAT_FILE=qwen2.5-0.5b-instruct-q4_k_m.gguf
ARG CHAT_SHA256=74a4da8c9fdbcd15bd1f6d01d621410d31c6fc00986f5eb687824e7b93d7a9db
ARG CHAT_ALIAS=qwen2.5-0.5b-instruct

ARG EMBED_REPO=second-state/All-MiniLM-L6-v2-Embedding-GGUF
ARG EMBED_REV=544f204f2eaa2d71361ffc74d6df7170285b286a
ARG EMBED_FILE=all-MiniLM-L6-v2-Q8_0.gguf
ARG EMBED_SHA256=263215c3cadd6e16740741a7624ab4cbb6c8e777688bd5331ecfbf5681c2f8ed
ARG EMBED_ALIAS=all-minilm-l6-v2

# ADD keeps the 490 MB download checksum-verified and identical for every
# platform (it is fetched once and reused for amd64 and arm64).
ADD --checksum=sha256:${CHAT_SHA256}  --chmod=0444 https://huggingface.co/${CHAT_REPO}/resolve/${CHAT_REV}/${CHAT_FILE}   /models/chat.gguf
ADD --checksum=sha256:${EMBED_SHA256} --chmod=0444 https://huggingface.co/${EMBED_REPO}/resolve/${EMBED_REV}/${EMBED_FILE} /models/embed.gguf

COPY licenses/ /licenses/
COPY --chmod=0755 entrypoint.sh /entrypoint.sh

ENV CHAT_ALIAS=${CHAT_ALIAS} EMBED_ALIAS=${EMBED_ALIAS} \
    LLM_CTX_SIZE=4096 LLM_THREADS=0
USER 10001
EXPOSE 8080 8081
HEALTHCHECK --interval=5s --timeout=3s --start-period=60s --retries=30 \
  CMD curl -fsS http://127.0.0.1:8080/health && curl -fsS http://127.0.0.1:8081/health || exit 1
ENTRYPOINT ["/entrypoint.sh"]

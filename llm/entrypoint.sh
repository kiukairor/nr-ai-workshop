#!/bin/sh
# Starts two llama.cpp servers: embeddings (:8081, background) and chat (:8080).
# If either one dies the container exits, so Docker restarts it.
set -eu
THREADS_ARG=""
if [ "${LLM_THREADS:-0}" != "0" ]; then THREADS_ARG="--threads ${LLM_THREADS}"; fi

/app/llama-server -m /models/embed.gguf --alias "${EMBED_ALIAS}" \
  --embeddings --pooling mean --ctx-size 512 \
  --host 0.0.0.0 --port 8081 --no-webui --threads 1 &
EMBED_PID=$!

# Qwen3 "thinks" before it answers unless told not to. For a workshop on a laptop CPU
# that only costs time and tokens, so reasoning is off (LLM_REASONING=on|off|auto).
# shellcheck disable=SC2086
/app/llama-server -m /models/chat.gguf --alias "${CHAT_ALIAS}" \
  --ctx-size "${LLM_CTX_SIZE}" --parallel 1 --jinja --reasoning "${LLM_REASONING:-off}" \
  --host 0.0.0.0 --port 8080 --no-webui ${THREADS_ARG} &
CHAT_PID=$!

trap 'kill $EMBED_PID $CHAT_PID 2>/dev/null; exit 0' TERM INT
while kill -0 $EMBED_PID 2>/dev/null && kill -0 $CHAT_PID 2>/dev/null; do sleep 2; done
echo "a llama-server process exited; stopping container" >&2
kill $EMBED_PID $CHAT_PID 2>/dev/null || true
exit 1

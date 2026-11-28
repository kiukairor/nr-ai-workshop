# Third-party components in this image

| Component | What | Licence | Source |
|---|---|---|---|
| llama.cpp (`llama-server`) | inference runtime | MIT | https://github.com/ggml-org/llama.cpp |
| Qwen3-0.6B (GGUF, Q4_K_M) | chat model, Alibaba Cloud; 4-bit GGUF conversion by unsloth | Apache-2.0 | https://huggingface.co/Qwen/Qwen3-0.6B (weights), https://huggingface.co/unsloth/Qwen3-0.6B-GGUF (the file in the image) |
| all-MiniLM-L6-v2 (GGUF, Q8_0) | embedding model, sentence-transformers; GGUF conversion by second-state | Apache-2.0 | https://huggingface.co/second-state/All-MiniLM-L6-v2-Embedding-GGUF |

The model weights are redistributed unmodified. Full licence texts are in this
directory. This image is workshop material and is not a New Relic or Alibaba product.

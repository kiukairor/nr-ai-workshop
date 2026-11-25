"""OpenAI SDK provider. Used for two paths:

  LLM_PROVIDER=local   the SDK is pointed at the local Qwen server (base_url), no key
  LLM_PROVIDER=openai  the SDK talks to api.openai.com with OPENAI_API_KEY

The New Relic agent instruments the SDK either way; there is no tracing code here.
"""

import json
import os

from openai import APIError, AsyncOpenAI

from llm_common import (TOOL_DESCRIPTION, TOOL_NAME, TOOL_SCHEMA, TOOL_SYSTEM_PROMPT, Answer, env_int)

ERRORS = (APIError,)
TOOLS = [{"type": "function", "function": {"name": TOOL_NAME, "description": TOOL_DESCRIPTION, "parameters": TOOL_SCHEMA}}]


class OpenAIProvider:
    def __init__(self, local: bool):
        self.local = local
        if local:
            self.name = "local"
            self.model = os.getenv("CHAT_MODEL", "qwen2.5-0.5b-instruct")
            self.embed_model = os.getenv("EMBED_MODEL", "all-minilm-l6-v2")
            self.health_url = os.getenv("LLM_BASE_URL", "http://llm:8080/v1").replace("/v1", "") + "/health"
            self.client = AsyncOpenAI(base_url=os.getenv("LLM_BASE_URL", "http://llm:8080/v1"), api_key="not-needed", timeout=120, max_retries=0)
            self.embed_client = AsyncOpenAI(base_url=os.getenv("EMBED_BASE_URL", "http://llm:8081/v1"), api_key="not-needed", timeout=30, max_retries=0)
            self.max_tokens = env_int("MAX_TOKENS", 96)
            self.error_modes = ["context", "timeout", "badparam"]
        else:
            if not os.getenv("OPENAI_API_KEY"):
                raise SystemExit("LLM_PROVIDER=openai needs OPENAI_API_KEY in your .env file.")
            self.name = "openai"
            self.model = os.getenv("OPENAI_MODEL") or "gpt-5-nano"
            self.embed_model = os.getenv("OPENAI_EMBED_MODEL") or "text-embedding-3-small"
            self.health_url = None
            self.client = AsyncOpenAI(timeout=60)  # reads OPENAI_API_KEY
            self.embed_client = self.client
            # Hosted small models reason before they answer, and reasoning counts against the limit.
            self.max_tokens = env_int("MAX_TOKENS", 1024)
            self.error_modes = ["badmodel", "timeout", "badparam"]

    def _limits(self, temperature: float | None = None) -> dict:
        if self.local:
            return {"max_tokens": self.max_tokens, **({} if temperature is None else {"temperature": temperature})}
        # api.openai.com: max_tokens is deprecated and current models only accept the default temperature.
        return {"max_completion_tokens": self.max_tokens}

    @staticmethod
    def _answer(resp) -> Answer:
        usage = getattr(resp, "usage", None)
        return Answer(
            text=resp.choices[0].message.content or "",
            model=resp.model,
            prompt_tokens=getattr(usage, "prompt_tokens", None),
            completion_tokens=getattr(usage, "completion_tokens", None),
        )

    async def chat(self, message: str, system: str, temperature: float = 0.7) -> Answer:
        resp = await self.client.chat.completions.create(
            model=self.model,
            messages=[{"role": "system", "content": system}, {"role": "user", "content": message}],
            **self._limits(temperature),
        )
        return self._answer(resp)

    async def stream(self, message: str, system: str, include_usage: bool = True):
        # Without stream_options.include_usage the API sends no token counts on a stream,
        # and New Relic then has no tokens to show.
        extra = {"stream_options": {"include_usage": True}} if include_usage else {}
        stream = await self.client.chat.completions.create(
            model=self.model,
            messages=[{"role": "system", "content": system}, {"role": "user", "content": message}],
            stream=True,
            **self._limits(0.7),
            **extra,
        )
        async for chunk in stream:
            if chunk.choices and chunk.choices[0].delta.content:
                yield chunk.choices[0].delta.content

    async def embed(self, texts: list[str]) -> list[list[float]]:
        resp = await self.embed_client.embeddings.create(model=self.embed_model, input=texts)
        return [d.embedding for d in resp.data]

    async def tool_chat(self, message: str, run_tool) -> Answer:
        messages = [{"role": "system", "content": TOOL_SYSTEM_PROMPT}, {"role": "user", "content": message}]
        first = await self.client.chat.completions.create(model=self.model, messages=messages, tools=TOOLS, **self._limits(0))
        calls = first.choices[0].message.tool_calls or []
        if not calls:  # the model answered without calling the tool
            answer = self._answer(first)
            answer.extra = {"tool_called": False}
            return answer
        call = calls[0]
        try:
            args = json.loads(call.function.arguments or "{}")
        except json.JSONDecodeError:
            args = {}
        result = run_tool(args.get("order_id", ""))
        messages.append({"role": "assistant", "content": None, "tool_calls": [call.model_dump()]})
        messages.append({"role": "tool", "tool_call_id": call.id, "content": result})
        final = await self.client.chat.completions.create(model=self.model, messages=messages, **self._limits(0.2))
        answer = self._answer(final)
        answer.extra = {"tool_called": True, "tool_args": args, "tool_result": result}
        return answer

    async def fail(self, mode: str, system: str):
        """Make one request that is certain to fail. Raises an openai.APIError subclass."""
        messages = [{"role": "system", "content": system}, {"role": "user", "content": "Say hello."}]
        if mode == "timeout":
            await self.client.with_options(timeout=0.05 if not self.local else 0.3, max_retries=0).chat.completions.create(
                model=self.model, messages=[messages[0], {"role": "user", "content": "Write a long essay about monitoring."}],
                **({"max_tokens": 400} if self.local else {"max_completion_tokens": 64}),
            )
        elif mode == "badmodel":
            await self.client.with_options(max_retries=0).chat.completions.create(model="model-that-does-not-exist", messages=messages, **self._limits())
        elif mode == "context":  # local only: 12,000 tokens into a 4,096-token context window
            await self.client.chat.completions.create(
                model=self.model, messages=[messages[0], {"role": "user", "content": "observability " * 6000}], **self._limits()
            )
        else:  # badparam
            await self.client.with_options(max_retries=0).chat.completions.create(
                model=self.model, messages=messages, **self._limits(),
                extra_body={"response_format": {"type": "not-a-real-format"}},
            )

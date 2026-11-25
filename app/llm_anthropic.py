"""Anthropic SDK provider (LLM_PROVIDER=anthropic, needs ANTHROPIC_API_KEY).

The New Relic agent instruments the SDK's messages.create and messages.stream;
there is no tracing code here.
"""

import os

import anthropic

from llm_common import (TOOL_DESCRIPTION, TOOL_NAME, TOOL_SCHEMA, TOOL_SYSTEM_PROMPT, Answer, env_int)

ERRORS = (anthropic.APIStatusError, anthropic.APIConnectionError)  # APITimeoutError is a connection error
TOOLS = [{"name": TOOL_NAME, "description": TOOL_DESCRIPTION, "input_schema": TOOL_SCHEMA, "strict": True}]


class AnthropicProvider:
    name = "anthropic"
    health_url = None
    embed = None  # Anthropic has no embeddings endpoint; the RAG demo falls back to keyword search
    error_modes = ["badmodel", "timeout", "badparam"]

    def __init__(self):
        if not os.getenv("ANTHROPIC_API_KEY"):
            raise SystemExit("LLM_PROVIDER=anthropic needs ANTHROPIC_API_KEY in your .env file.")
        self.client = anthropic.AsyncAnthropic(timeout=60.0)  # reads ANTHROPIC_API_KEY
        # Workshop default: the lowest-cost current model. Override with ANTHROPIC_MODEL.
        self.model = os.getenv("ANTHROPIC_MODEL") or "claude-haiku-5-5"
        # Thinking is on by default on this model and counts against max_tokens, so leave
        # room; the system prompt is what keeps the answers short. No temperature: current
        # models reject non-default sampling parameters.
        self.max_tokens = env_int("MAX_TOKENS", 1024)
        self.effort = os.getenv("ANTHROPIC_EFFORT") or "low"

    def _common(self) -> dict:
        return {"model": self.model, "max_tokens": self.max_tokens, "output_config": {"effort": self.effort}}

    @staticmethod
    def _answer(resp) -> Answer:
        if resp.stop_reason == "refusal":
            text = "The model declined to answer this request."
        else:
            # content is a list of blocks (thinking, text, tool_use, ...): keep the text ones
            text = "".join(block.text for block in resp.content if block.type == "text")
        return Answer(text=text, model=resp.model, prompt_tokens=resp.usage.input_tokens, completion_tokens=resp.usage.output_tokens)

    async def chat(self, message: str, system: str, temperature: float | None = None) -> Answer:
        resp = await self.client.messages.create(system=system, messages=[{"role": "user", "content": message}], **self._common())
        return self._answer(resp)

    async def stream(self, message: str, system: str, include_usage: bool = True):
        # Token usage is always part of an Anthropic stream; include_usage is an OpenAI-only switch.
        async with self.client.messages.stream(system=system, messages=[{"role": "user", "content": message}], **self._common()) as stream:
            async for text in stream.text_stream:
                yield text

    async def tool_chat(self, message: str, run_tool) -> Answer:
        messages = [{"role": "user", "content": message}]
        first = await self.client.messages.create(system=TOOL_SYSTEM_PROMPT, messages=messages, tools=TOOLS, **self._common())
        tool_uses = [block for block in first.content if block.type == "tool_use"]
        if first.stop_reason != "tool_use" or not tool_uses:  # the model answered without calling the tool
            answer = self._answer(first)
            answer.extra = {"tool_called": False}
            return answer
        # Send the assistant turn back unchanged (it may contain thinking blocks), then
        # every tool result in ONE user message.
        messages.append({"role": "assistant", "content": first.content})
        results, args, result = [], {}, ""
        for block in tool_uses:
            args = block.input
            result = run_tool(str(args.get("order_id", "")))
            results.append({"type": "tool_result", "tool_use_id": block.id, "content": result})
        messages.append({"role": "user", "content": results})
        final = await self.client.messages.create(system=TOOL_SYSTEM_PROMPT, messages=messages, tools=TOOLS, **self._common())
        answer = self._answer(final)
        answer.extra = {"tool_called": True, "tool_args": args, "tool_result": result}
        return answer

    async def fail(self, mode: str, system: str):
        """Make one request that is certain to fail. Raises an anthropic.APIError subclass."""
        messages = [{"role": "user", "content": "Say hello."}]
        if mode == "timeout":
            await self.client.with_options(timeout=0.05, max_retries=0).messages.create(system=system, messages=messages, **self._common())
        elif mode == "badmodel":  # 404 NotFoundError
            await self.client.with_options(max_retries=0).messages.create(
                system=system, messages=messages, **{**self._common(), "model": "claude-model-that-does-not-exist"}
            )
        else:  # badparam: 400 BadRequestError, the API rejects an effort level that does not exist
            await self.client.with_options(max_retries=0).messages.create(
                system=system, messages=messages, **{**self._common(), "output_config": {"effort": "not-a-real-effort"}}
            )

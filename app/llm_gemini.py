"""Google Gen AI SDK provider (LLM_PROVIDER=gemini, needs GEMINI_API_KEY).

The New Relic agent instruments generate_content, generate_content_stream and
embed_content of this SDK (sync and async); there is no tracing code here.
Two things matter for what New Relic can read:
  * call the SDK with keyword arguments (model=, contents=, config=)
  * pass config as a types.GenerateContentConfig object, not a dict
"""

import os

import httpx2
from google import genai
from google.genai import errors, types

from llm_common import (TOOL_DESCRIPTION, TOOL_NAME, TOOL_SCHEMA, TOOL_SYSTEM_PROMPT, Answer, env_int)

# API errors (400 bad key, 404 unknown model, 429 quota, 5xx) and transport timeouts
ERRORS = (errors.APIError, httpx2.TransportError)

_TOOL_PARAMETERS = {k: v for k, v in TOOL_SCHEMA.items() if k != "additionalProperties"}
TOOLS = [types.Tool(function_declarations=[
    types.FunctionDeclaration(name=TOOL_NAME, description=TOOL_DESCRIPTION, parameters_json_schema=_TOOL_PARAMETERS)
])]


class GeminiProvider:
    name = "gemini"
    health_url = None
    error_modes = ["badmodel", "timeout", "badparam"]

    def __init__(self):
        if not os.getenv("GEMINI_API_KEY"):
            raise SystemExit("LLM_PROVIDER=gemini needs GEMINI_API_KEY in your .env file.")
        self.client = genai.Client(api_key=os.environ["GEMINI_API_KEY"], http_options=types.HttpOptions(timeout=60_000))
        # Workshop default: the lowest-priced Flash-class model with a free tier. Override with GEMINI_MODEL.
        self.model = os.getenv("GEMINI_MODEL") or "gemini-3.1-flash-lite"
        embed_model = os.getenv("GEMINI_EMBED_MODEL") or "gemini-embedding-001"
        self.embed_model = None if embed_model.lower() == "none" else embed_model
        if self.embed_model is None:
            self.embed = None  # the RAG demo then falls back to keyword search
        # Thinking tokens count against the limit, so leave room; the system prompt keeps answers short.
        self.max_tokens = env_int("MAX_TOKENS", 1024)

    def _config(self, system: str, **more) -> types.GenerateContentConfig:
        return types.GenerateContentConfig(system_instruction=system, max_output_tokens=self.max_tokens, **more)

    def _answer(self, resp) -> Answer:
        usage = resp.usage_metadata
        return Answer(
            text=resp.text or "",
            model=resp.model_version or self.model,
            prompt_tokens=getattr(usage, "prompt_token_count", None),
            completion_tokens=getattr(usage, "candidates_token_count", None),
        )

    async def chat(self, message: str, system: str, temperature: float | None = None) -> Answer:
        resp = await self.client.aio.models.generate_content(model=self.model, contents=message, config=self._config(system))
        return self._answer(resp)

    async def stream(self, message: str, system: str, include_usage: bool = True):
        # Token usage is always part of a Gemini stream; include_usage is an OpenAI-only switch.
        stream = await self.client.aio.models.generate_content_stream(model=self.model, contents=message, config=self._config(system))
        async for chunk in stream:
            if chunk.text:
                yield chunk.text

    async def embed(self, texts: list[str]) -> list[list[float]]:
        resp = await self.client.aio.models.embed_content(model=self.embed_model, contents=texts)
        return [e.values for e in resp.embeddings]

    async def tool_chat(self, message: str, run_tool) -> Answer:
        # We run the tool ourselves (like the other providers), so switch the SDK's automatic calling off.
        config = self._config(TOOL_SYSTEM_PROMPT, tools=TOOLS,
                              automatic_function_calling=types.AutomaticFunctionCallingConfig(disable=True))
        first = await self.client.aio.models.generate_content(model=self.model, contents=message, config=config)
        calls = first.function_calls or []
        if not calls:  # the model answered without calling the tool
            answer = self._answer(first)
            answer.extra = {"tool_called": False}
            return answer
        call = calls[0]
        args = dict(call.args or {})
        result = run_tool(str(args.get("order_id", "")))
        contents = [
            types.Content(role="user", parts=[types.Part.from_text(text=message)]),
            first.candidates[0].content,  # the model turn, unchanged (it carries the thought signature)
            types.Content(role="user", parts=[types.Part.from_function_response(name=call.name, response={"result": result})]),
        ]
        final = await self.client.aio.models.generate_content(model=self.model, contents=contents, config=config)
        answer = self._answer(final)
        answer.extra = {"tool_called": True, "tool_args": args, "tool_result": result}
        return answer

    async def fail(self, mode: str, system: str):
        """Make one request that is certain to fail."""
        if mode == "timeout":  # 1 ms: raises httpx2.ReadTimeout / ConnectTimeout
            config = self._config(system, http_options=types.HttpOptions(timeout=1))
            await self.client.aio.models.generate_content(model=self.model, contents="Say hello.", config=config)
        elif mode == "badmodel":  # 404 NOT_FOUND
            await self.client.aio.models.generate_content(model="gemini-model-that-does-not-exist", contents="Say hello.", config=self._config(system))
        else:  # badparam: 400 INVALID_ARGUMENT, temperature must be between 0 and 2
            await self.client.aio.models.generate_content(model=self.model, contents="Say hello.", config=self._config(system, temperature=99.0))

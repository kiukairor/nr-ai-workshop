"""Things every provider shares: the result type, prompts and the demo tool."""

import os
from dataclasses import dataclass, field


@dataclass
class Answer:
    text: str
    model: str | None = None
    prompt_tokens: int | None = None
    completion_tokens: int | None = None
    extra: dict = field(default_factory=dict)


SYSTEM_PROMPT = "You are a concise assistant for an observability workshop. Answer in at most two sentences."
TOOL_SYSTEM_PROMPT = "You are an order-support assistant. Use the get_order_status tool to look up orders."

# One tool, described once, converted by each provider to its own wire format.
TOOL_NAME = "get_order_status"
TOOL_DESCRIPTION = "Look up the delivery status of a customer order."
TOOL_SCHEMA = {
    "type": "object",
    "properties": {"order_id": {"type": "string", "description": "The order number, e.g. 1001"}},
    "required": ["order_id"],
    "additionalProperties": False,
}


def env_int(name: str, default: int) -> int:
    try:
        return int(os.getenv(name) or default)
    except ValueError:
        return default

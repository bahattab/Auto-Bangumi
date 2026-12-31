"""Shared output contract of LLM parsing: Episode shape, JSON schema and prompts.

Physically split from llm.py to break the llm ↔ providers import cycle; llm.py
re-exports
these names, so external import paths (tests included) are unchanged.
"""

from typing import Any

from pydantic import BaseModel


class Episode(BaseModel):
    """Target shape of LLM structured output (same fields as models.bangumi.Episode)."""

    title_en: str | None
    title_zh: str | None
    title_jp: str | None
    season: int
    season_raw: str
    episode: int
    sub: str
    group: str
    resolution: str
    source: str


# Anthropic structured output requires all properties listed in required,
# additionalProperties false, and no min/max constraints etc.
EPISODE_JSON_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "title_en": {"type": ["string", "null"]},
        "title_zh": {"type": ["string", "null"]},
        "title_jp": {"type": ["string", "null"]},
        "season": {"type": "integer"},
        "season_raw": {"type": "string"},
        "episode": {"type": "integer"},
        "sub": {"type": "string"},
        "group": {"type": "string"},
        "resolution": {"type": "string"},
        "source": {"type": "string"},
    },
    "required": [
        "title_en",
        "title_zh",
        "title_jp",
        "season",
        "season_raw",
        "episode",
        "sub",
        "group",
        "resolution",
        "source",
    ],
    "additionalProperties": False,
}


DEFAULT_PROMPT = """\
You will now play the role of a super assistant.
Your task is to extract structured data from unstructured text content and output it in JSON format.
If you are unable to extract any information, please keep all fields and leave the field empty or default value like `''`, `None`.
But Do not fabricate data!
"""

# Gemini uses response_mime_type + a prompt describing the JSON shape (avoiding SDK
# schema types clashing with the type checker), so list the fields explicitly
GEMINI_JSON_INSTRUCTION = (
    "Output a single JSON object with exactly these keys: "
    "title_en (string or null), title_zh (string or null), "
    "title_jp (string or null), season (integer), season_raw (string), "
    "episode (integer), sub (string), group (string), "
    "resolution (string), source (string)."
)

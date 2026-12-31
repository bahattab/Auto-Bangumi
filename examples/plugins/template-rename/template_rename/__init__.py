"""Example plugin: a rename template with its own filters.

A template looks like ``{bangumi_name|sanitize} S{season|pad:2}E{episode|pad:2}``:
``{field|filter|filter:arg}``, applied left to right. The rendered result is the
file name stem; subtitles get ``.language`` appended, then the extension is added.
Unlike the built-in ``template`` (Jinja2), this has its own filter table and needs no
third-party library.

A broken template is rejected when the config is saved (``field_validator``). If the
result is an empty name or contains a path separator, :class:`RenameSkipped` is
raised: the host keeps the original file name and notifies the user, and never
renames to anything else.
"""

import re
from collections.abc import Callable
from typing import Any

from pydantic import BaseModel, Field, field_validator

from ab_sdk import Plugin, points, provider
from ab_sdk.rename import RenameInput, RenameSkipped, RenameStrategy, pad

# Characters not allowed in file names on some operating system
_ILLEGAL = re.compile(r'[<>:"/\\|?*\x00-\x1f]')

FILTERS: dict[str, Callable[..., Any]] = {
    "pad": lambda v, width="2": pad(v, int(width)),
    "sanitize": lambda v: " ".join(_ILLEGAL.sub(" ", str(v)).split()),
    "short": lambda v, n="30": str(v)[: int(n)].rstrip(),
    "upper": lambda v: str(v).upper(),
    "lower": lambda v: str(v).lower(),
}
FIELDS = (
    "title",
    "bangumi_name",
    "season",
    "episode",
    "episode_type",
    "group",
    "kind",
    "language",
)
_TOKEN = re.compile(r"\{([^{}]*)\}")

SAMPLE = RenameInput(
    kind="media",
    media_path="[G] Sample - 01.mkv",
    title="Sample",
    bangumi_name="Sample (2024)",
    season=1,
    episode=1,
    suffix=".mkv",
    group="G",
)


def render(template: str, f: RenameInput) -> str:
    def expand(match: re.Match[str]) -> str:
        name, *chain = match.group(1).split("|")
        if name not in FIELDS:
            raise ValueError(f"unknown field {name!r}, available: {', '.join(FIELDS)}")
        value: Any = getattr(f, name) or ""
        for step in chain:
            fn, _, arg = step.partition(":")
            if fn not in FILTERS:
                raise ValueError(
                    f"unknown filter {fn!r}, available: {', '.join(FILTERS)}"
                )
            value = FILTERS[fn](value, *([arg] if arg else []))
        return str(value)

    return _TOKEN.sub(expand, template)


class Options(BaseModel):
    template: str = Field(
        "{bangumi_name|sanitize} S{season|pad:2}E{episode|pad:2}",
        title="File name template",
        description=(
            "{field|filter:arg}. Fields: " + ", ".join(FIELDS) + ". Filters: "
            "pad:width, sanitize (remove illegal characters), short:length, upper, "
            "lower"
        ),
    )

    @field_validator("template")
    @classmethod
    def _check(cls, value: str) -> str:
        render(value, SAMPLE)  # A bad field or filter raises ValueError; save gets 422
        return value


class Strategy:
    def __init__(self, template: str) -> None:
        self.template = template

    def target_name(self, f: RenameInput) -> str:
        stem = render(self.template, f).strip()
        if not stem.strip(".") or "/" in stem or "\\" in stem:
            raise RenameSkipped(f"unusable template result: {stem!r}")
        language = f".{f.language}" if f.kind == "subtitle" and f.language else ""
        return f"{stem}{language}{f.suffix}"


class TemplateRename(Plugin[Options]):
    config_model = Options

    @provider(points.RENAME_STRATEGY, id="mini-template")
    def strategy(self) -> RenameStrategy:
        return Strategy(self.config.template)

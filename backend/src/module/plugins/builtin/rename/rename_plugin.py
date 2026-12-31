"""Builtin plugin: rename methods ``pn``, ``advance`` and ``template``
(``rename_strategy``).

``pn`` / ``advance`` output is byte-for-byte the same as 3.x. ``template`` renders
the file stem (no extension) with a Jinja2 sandboxed template; subtitles get
``.<language>`` appended automatically, then the extension.

Note: title / bangumi_name come from file / folder names already on disk (a single
path component) and are not sanitized for reserved characters: adding sanitization
would mass-rename existing seeding libraries (e.g. titles with ":") after upgrade
(#721 review). Movies / theatrical releases are ``Title (Year).ext``, no SxxExx.
"""

from jinja2 import StrictUndefined, Template, TemplateError
from jinja2.sandbox import SandboxedEnvironment
from pydantic import BaseModel, Field, field_validator

from ab_sdk import Plugin, PluginContext, points, provider
from ab_sdk.rename import RenameInput, RenameSkipped, RenameStrategy, pad

DEFAULT_TEMPLATE = "{{ title }} S{{ season|pad(2) }}E{{ episode|pad(2) }}"

# Saving config trial-renders with this; templates that cannot produce a valid
# filename are rejected
SAMPLE = RenameInput(
    kind="media",
    media_path="[Group] Sample - 01 [1080p].mkv",
    title="Sample",
    bangumi_name="Sample (2024)",
    season=1,
    episode=1,
    suffix=".mkv",
    group="Group",
)

# StrictUndefined: a mistyped variable errors on save instead of rendering empty
_env = SandboxedEnvironment(undefined=StrictUndefined, autoescape=False)
_env.filters["pad"] = pad


def _language(f: RenameInput) -> str:
    return f".{f.language}" if f.kind == "subtitle" else ""


def standard_name(base: str, f: RenameInput) -> str:
    """``{base} SxxEyy[.<language>].ext``; movies: ``{base}[.<language>].ext``."""
    if f.episode_type == "movie":
        return f"{base}{_language(f)}{f.suffix}"
    return f"{base} S{pad(f.season)}E{pad(f.episode)}{_language(f)}{f.suffix}"


class PnRename:
    """``pn``: named after the title parsed from the filename."""

    def target_name(self, f: RenameInput) -> str:
        return standard_name(f.title, f)


class AdvanceRename:
    """``advance``: named after the bangumi folder name."""

    def target_name(self, f: RenameInput) -> str:
        return standard_name(f.bangumi_name, f)


class TemplateRename:
    """``template``: on render failure or unsafe filename raise RenameSkipped; the
    host keeps the original name and notifies the user. Never fall back to pn."""

    def __init__(self, template: Template) -> None:
        self._template = template

    def target_name(self, f: RenameInput) -> str:
        try:
            stem = self._template.render(
                title=f.title,
                bangumi_name=f.bangumi_name,
                season=f.season,
                episode=f.episode,
                episode_type=f.episode_type,
                group=f.group or "",
                kind=f.kind,
                language=f.language,
            ).strip()
        except Exception as e:
            raise RenameSkipped(f"template rendering failed: {e}") from None
        if not stem or not stem.strip("."):
            raise RenameSkipped("template rendered an empty result")
        if any(c in "/\\" or ord(c) < 32 for c in stem):
            raise RenameSkipped(
                "template result contains path separators or control characters: "
                f"{stem!r}"
            )
        return f"{stem}{_language(f)}{f.suffix}"


def compile_template(source: str) -> TemplateRename:
    """Compile and trial-render with sample files; raise ValueError if invalid (422
    when saving config)."""
    try:
        strategy = TemplateRename(_env.from_string(source))
    except TemplateError as e:
        raise ValueError(f"template syntax error: {e}") from None
    try:
        strategy.target_name(SAMPLE)
    except RenameSkipped as e:
        raise ValueError(str(e)) from None
    return strategy


class Options(BaseModel):
    template: str = Field(
        default=DEFAULT_TEMPLATE,
        title="Filename template",
        description=(
            "Jinja2 template used when the rename method is template; renders the file "
            "stem (no extension; language is appended to subtitles automatically). "
            "Variables: title, bangumi_name, season, episode, episode_type (episode / "
            "movie / special), group, kind (media / subtitle), language; filter pad(n) "
            "zero-pads a number to n digits. Files whose render fails or whose result "
            "contains path separators keep their name, and a notification is sent."
        ),
    )

    @field_validator("template")
    @classmethod
    def _check_template(cls, value: str) -> str:
        compile_template(value)
        return value


class RenamePlugin(Plugin[Options]):
    config_model = Options

    def __init__(self, ctx: PluginContext) -> None:
        super().__init__(ctx)
        self._template = compile_template(self.config.template)

    @provider(points.RENAME_STRATEGY, id="pn")
    def pn_strategy(self) -> RenameStrategy:
        return PnRename()

    @provider(points.RENAME_STRATEGY, id="advance")
    def advance_strategy(self) -> RenameStrategy:
        return AdvanceRename()

    @provider(points.RENAME_STRATEGY, id="template")
    def template_strategy(self) -> RenameStrategy:
        return self._template

from dataclasses import dataclass
from os.path import expandvars
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from ab_sdk.rename import CORE_ID


def _expand(value: str | None) -> str:
    """Expand shell environment variables in *value*, returning empty string for None."""
    return expandvars(value) if value else ""


class Program(BaseModel):
    """Scheduler timing and WebUI port settings."""

    rss_time: int = Field(default=900, description="Sleep time")
    rename_time: int = Field(default=60, description="Rename times in one loop")
    webui_port: int = Field(default=7892, description="WebUI port")


class DownloaderOptions(BaseModel):
    """Connection options of a downloader instance (``options`` of the entries in
    ``plugins.instances`` whose point is downloader).

    ``host`` / ``username`` / ``password`` are stored in fields with a trailing
    underscore and read through properties, which expand ``$VAR`` references.
    """

    host_: str = Field(
        default="172.17.0.1:8080", alias="host", description="Downloader host"
    )
    username_: str = Field(
        default="admin", alias="username", description="Downloader username"
    )
    # Same as ab_sdk.secret_field(); a plain Field lets the type checker see the alias
    password_: str = Field(
        default="adminadmin",
        alias="password",
        description="Downloader password",
        json_schema_extra={"secret": True},
    )
    path: str = Field(default="/downloads/Bangumi", description="Downloader path")
    ssl: bool = Field(default=False, description="Downloader ssl")

    @property
    def host(self):
        return _expand(self.host_)

    @property
    def username(self):
        return _expand(self.username_)

    @property
    def password(self):
        return _expand(self.password_)


@dataclass(frozen=True)
class DownloaderInstance:
    """Read-only view of a downloader instance, variables expanded (``type`` is the
    Provider id)."""

    id: str
    type: str
    host: str
    username: str
    password: str
    path: str
    ssl: bool


class RSSParser(BaseModel):
    """RSS feed parsing settings."""

    enable: bool = Field(default=True, description="Enable RSS parser")
    filter: list[str] = Field(default=["720", r"\d+-\d+"], description="Filter")
    language: str = "zh"
    engine: Literal["classic", "tokenizer"] = Field(
        default="classic",
        description="Title parser engine (classic or tokenizer Preview)",
    )


class BangumiManage(BaseModel):
    """File organisation and renaming settings."""

    enable: bool = Field(default=True, description="Enable bangumi manage")
    eps_complete: bool = Field(default=False, description="Enable eps complete")
    group_tag: bool = Field(default=False, description="Enable group tag")
    remove_bad_torrent: bool = Field(default=False, description="Remove bad torrent")
    # When off, refresh_rss no longer stores unmatched torrents (orphan records). Those
    # entries are matched again in memory every round (cheap), and a rule added later
    # catches older episodes still in the feed at once
    track_orphans: bool = Field(
        default=True, description="Persist unmatched (orphan) torrents"
    )


class Log(BaseModel):
    """Logging verbosity settings."""

    debug_enable: bool = Field(default=False, description="Enable debug")


class Network(BaseModel):
    """External data-source base URLs.

    Overridable so users behind a GFW/mirror can point TMDB and bgm.tv at a
    reachable host (#1040, #1042). Defaults are the official endpoints.
    """

    tmdb_base_url: str = Field(
        default="https://api.themoviedb.org", description="TMDB API base URL"
    )
    # Empty = built-in shared key; your own key avoids its rate limit (#975)
    tmdb_api_key: str = Field(default="", description="Custom TMDB API key")
    bgm_base_url: str = Field(
        default="https://api.bgm.tv", description="Bangumi (bgm.tv) API base URL"
    )


class Translator(BaseModel):
    """Display-only translation of external text in the web UI."""

    enable: bool = Field(
        default=True, description="Translate external text for display"
    )
    base_url: str = Field(
        default="",
        description=(
            "LibreTranslate-compatible server. Empty = public Google / MyMemory."
        ),
    )
    api_key: str = Field(default="", description="LibreTranslate API key")


class Proxy(BaseModel):
    """HTTP/SOCKS proxy settings. Credentials support ``$VAR`` expansion."""

    enable: bool = Field(default=False, description="Enable proxy")
    type: str = Field(default="http", description="Proxy type")
    host: str = Field(default="", description="Proxy host")
    port: int = Field(default=0, description="Proxy port")
    username_: str = Field(default="", alias="username", description="Proxy username")
    password_: str = Field(default="", alias="password", description="Proxy password")

    @property
    def username(self):
        return _expand(self.username_)

    @property
    def password(self):
        return _expand(self.password_)


class NotificationProvider(BaseModel):
    """Configuration for a single notification provider."""

    # Channels provided by plugins can carry their own fields (passed to the plugin as
    # NotifierSettings.extra): keep unknown fields, or saving would drop them
    model_config = ConfigDict(extra="allow")

    type: str = Field(
        default=..., description="Provider type (telegram, discord, bark, etc.)"
    )
    enabled: bool = Field(default=True, description="Whether this provider is enabled")

    # Common fields (with env var expansion)
    token_: str | None = Field(default=None, alias="token", description="Auth token")
    chat_id_: str | None = Field(
        default=None, alias="chat_id", description="Chat/channel ID"
    )

    # Provider-specific fields
    webhook_url_: str | None = Field(
        default=None, alias="webhook_url", description="Webhook URL for discord/wecom"
    )
    server_url_: str | None = Field(
        default=None, alias="server_url", description="Server URL for gotify/bark"
    )
    device_key_: str | None = Field(
        default=None, alias="device_key", description="Device key for bark"
    )
    user_key_: str | None = Field(
        default=None, alias="user_key", description="User key for pushover"
    )
    api_token_: str | None = Field(
        default=None, alias="api_token", description="API token for pushover"
    )
    template: str | None = Field(
        default=None,
        description=(
            "Custom message template ({{title}}/{{season}}/{{episode}}/"
            "{{poster_url}}); falls back to the default message when unset. "
            "Webhook renders it as JSON; other providers render it as plain "
            "text."
        ),
    )
    url_: str | None = Field(
        default=None,
        alias="url",
        description="URL for generic webhook provider; tap-to-open URL for bark",
    )
    # Optional Bark push parameters; empty ones are not sent
    sound: str | None = Field(default=None, description="Bark sound name")
    group: str | None = Field(default=None, description="Bark message group")
    level: str | None = Field(
        default=None,
        description="Bark interruption level: active/timeSensitive/passive/critical",
    )
    icon: str | None = Field(
        default=None, description="Bark icon URL; defaults to the poster URL"
    )

    @property
    def token(self) -> str:
        return _expand(self.token_)

    @property
    def chat_id(self) -> str:
        return _expand(self.chat_id_)

    @property
    def webhook_url(self) -> str:
        return _expand(self.webhook_url_)

    @property
    def server_url(self) -> str:
        return _expand(self.server_url_)

    @property
    def device_key(self) -> str:
        return _expand(self.device_key_)

    @property
    def user_key(self) -> str:
        return _expand(self.user_key_)

    @property
    def api_token(self) -> str:
        return _expand(self.api_token_)

    @property
    def url(self) -> str:
        return _expand(self.url_)


class Notification(BaseModel):
    """Notification configuration supporting multiple providers."""

    enable: bool = Field(default=False, description="Enable notification system")
    providers: list[NotificationProvider] = Field(
        default_factory=list, description="List of notification providers"
    )
    base_url: str = Field(
        default="",
        description=(
            "Public base URL used to build absolute poster URLs for "
            "notification providers. Empty = omit the poster field entirely."
        ),
    )


class LLMProviderOverride(BaseModel):
    """Credentials/model/endpoint override of one provider (masked: named api_key)."""

    api_key: str = Field(default="", description="Provider API key")
    model: str = Field(default="", description="Model override")
    base_url: str = Field(default="", description="Base URL override")


class LLM(BaseModel):
    """LLM title parsing, with support for several providers.

    ``provider="openai"`` stands for any OpenAI-compatible endpoint (DeepSeek, Ollama,
    LM Studio, OpenRouter, OneAPI and so on connect through ``base_url``).
    The flat ``api_key/model/base_url`` are older fields, kept so that existing users
    need no migration; ``providers`` holds the overrides by provider id, see
    ``effective()``.
    """

    enable: bool = Field(default=False, description="Enable LLM parser")
    # Any registry id: the three built-in ones, base_url presets, installed plugins
    provider: str = Field(default="openai", min_length=1, description="LLM provider id")
    api_key: str = Field(default="", description="LLM api key")
    model: str = Field(default="gpt-6.1-terra", description="LLM model name")
    base_url: str = Field(
        default="",
        description=(
            "Custom base URL, only used by the openai provider. Empty = official API."
        ),
    )
    mode: Literal["fallback", "primary"] = Field(
        default="fallback",
        description=(
            "fallback: regex first, LLM only when regex fails; "
            "primary: LLM first, regex as safety net"
        ),
    )
    timeout: float = Field(default=20.0, ge=1.0, description="LLM request timeout")
    cache_ttl: int = Field(
        default=900,
        ge=0,
        description="Seconds to cache LLM parse successes and failures; 0 disables",
    )
    max_concurrency: int = Field(
        default=2,
        ge=1,
        description="Maximum concurrent LLM parse requests",
    )
    failure_threshold: int = Field(
        default=3,
        ge=1,
        description="Consecutive LLM failures before temporarily skipping calls",
    )
    failure_backoff: int = Field(
        default=300,
        ge=0,
        description="Seconds to skip LLM calls after failure_threshold is reached",
    )
    providers: dict[str, LLMProviderOverride] = Field(
        default_factory=dict,
        description="Per-provider overrides keyed by provider id",
    )

    def effective(self, provider_id: str | None = None) -> tuple[str, str, str]:
        """Return (api_key, model, base_url).

        With a providers[id] override, use its values (possibly empty: the adapter
        then falls back to that provider's own endpoint/model). There is no fallback
        to the flat openai fields across providers, or DeepSeek and others would get
        openai's model/base_url. The flat fields apply only without an override (the
        built-in openai path).
        """
        pid = provider_id or self.provider
        override = self.providers.get(pid)
        if override is None:
            return self.api_key, self.model, self.base_url
        return override.api_key, override.model, override.base_url


class Security(BaseModel):
    """Access control configuration for the login endpoint and MCP server.

    Both ``login_whitelist`` and ``mcp_whitelist`` accept IPv4/IPv6 CIDR ranges.
    An empty ``login_whitelist`` allows all IPs; an empty ``mcp_whitelist``
    denies all IP-based access (tokens still work).
    """

    login_whitelist: list[str] = Field(
        default_factory=list,
        description="IP/CIDR whitelist for login access. Empty = allow all.",
    )
    login_tokens: list[str] = Field(
        default_factory=list,
        description="API bearer tokens that bypass login authentication.",
    )
    mcp_whitelist: list[str] = Field(
        default_factory=list,
        description="IP/CIDR whitelist for MCP access. Empty = deny all.",
    )
    mcp_tokens: list[str] = Field(
        default_factory=list,
        description="API bearer tokens for MCP access.",
    )
    webauthn_rp_id: str = Field(
        default="",
        description=(
            "WebAuthn relying-party ID. Empty = derive from the request "
            "headers instead."
        ),
    )
    webauthn_origin: str = Field(
        default="",
        description=(
            "Expected WebAuthn origin. Empty = derive from the request headers instead."
        ),
    )


class Update(BaseModel):
    """In-app update settings.

    ``channel``: only stable versions, or pre-releases (beta) as well.
    ``auto_check``: the front end checks once when the settings page opens; the backend
    checks every 24 hours and reports a new version in the notification center.
    """

    channel: Literal["stable", "beta"] = Field(
        default="stable", description="Update channel"
    )
    auto_check: bool = Field(default=True, description="Auto-check for updates")


DOWNLOADER_POINT = "downloader"
DEFAULT_DOWNLOADER_ID = "default"


class PluginInstance(BaseModel):
    """One instance of a multi-instance extension point (only downloaders so far):
    implemented by ``provider``, configured by ``options``. Secret fields are masked
    by the ``secret_field`` rules."""

    id: str = Field(min_length=1, description="Instance id")
    point: str = Field(description="Extension point")
    provider: str = Field(description="Provider id")
    options: dict[str, Any] = Field(default_factory=dict)


def _default_instances() -> list[PluginInstance]:
    return [
        PluginInstance(
            id=DEFAULT_DOWNLOADER_ID,
            point=DOWNLOADER_POINT,
            provider="qbittorrent",
            options=DownloaderOptions().model_dump(by_alias=True),
        )
    ]


class Slots(BaseModel):
    """Provider choice: extension point → Provider id (an instance id for downloader)."""

    downloader: str = Field(
        default=DEFAULT_DOWNLOADER_ID, description="Default downloader instance id"
    )
    rename_strategy: str = Field(default="pn", description="Rename method")
    # The built-in hold / replace may only replace on a strict revision upgrade where
    # the new torrent is the sole occupant
    conflict_policy: str = Field(
        default="hold",
        description="How to handle a higher revision targeting an existing episode",
    )
    media_files: str = Field(default=CORE_ID, description="Media file classifier")


class Plugins(BaseModel):
    """Plugin system settings.

    By default built-in plugins are enabled and all others disabled. Plugins from the
    local directory or pip are unsigned: they load only with ``allow_unsigned`` on.
    """

    allow_unsigned: bool = Field(
        default=False, description="Allow loading unsigned (local / pip) plugins"
    )
    dev_mode: bool = Field(
        default=False,
        description="Reload local plugins automatically when their files change",
    )
    enabled: dict[str, bool] = Field(
        default_factory=dict, description="Per-plugin enable switch, keyed by id"
    )
    options: dict[str, dict[str, Any]] = Field(
        default_factory=dict, description="Per-plugin options, keyed by id"
    )
    hook_order: dict[str, list[str]] = Field(
        default_factory=dict,
        description="Explicit hook order per extension point (plugin ids)",
    )
    slots: Slots = Field(default_factory=Slots)
    instances: list[PluginInstance] = Field(default_factory=_default_instances)

    @model_validator(mode="after")
    def _check_instances(self) -> Plugins:
        ids = [i.id for i in self.instances]
        if len(ids) != len(set(ids)):
            raise ValueError(f"duplicate plugin instance id in {ids}")
        for instance in self.instances:
            if instance.point == DOWNLOADER_POINT:
                DownloaderOptions.model_validate(instance.options)
        if not any(
            i.id == self.slots.downloader and i.point == DOWNLOADER_POINT
            for i in self.instances
        ):
            raise ValueError(
                f"slots.downloader {self.slots.downloader!r} "
                "is not a downloader instance"
            )
        return self


class Config(BaseModel):
    """Root configuration model composed of all subsection models."""

    program: Program = Program()
    rss_parser: RSSParser = RSSParser()
    bangumi_manage: BangumiManage = BangumiManage()
    log: Log = Log()
    network: Network = Network()
    translator: Translator = Translator()
    proxy: Proxy = Proxy()
    notification: Notification = Notification()
    llm: LLM = LLM()
    security: Security = Security()
    update: Update = Update()
    plugins: Plugins = Plugins()

    @property
    def downloader(self) -> DownloaderInstance:
        """The default downloader instance (``plugins.slots.downloader``)."""
        return self.downloader_instance(self.plugins.slots.downloader)

    def downloader_instance(self, instance_id: str) -> DownloaderInstance:
        instance = next(
            (
                i
                for i in self.plugins.instances
                if i.id == instance_id and i.point == DOWNLOADER_POINT
            ),
            None,
        )
        if instance is None:
            raise KeyError(f"unknown downloader instance {instance_id!r}")
        options = DownloaderOptions.model_validate(instance.options)
        return DownloaderInstance(
            id=instance.id,
            type=instance.provider,
            host=options.host,
            username=options.username,
            password=options.password,
            path=options.path,
            ssl=options.ssl,
        )

    def model_dump(self, *args, by_alias=True, **kwargs):
        return super().model_dump(*args, by_alias=by_alias, **kwargs)

"""Build notification providers by ``type`` from the extension registry (single
entry for built-ins and plugins)."""

from typing import TYPE_CHECKING

from ab_sdk import points
from ab_sdk.notify import NotificationMessage, Notifier, NotifierSettings
from module.models.bangumi import Notification
from module.plugin.host import CORE, get_registry

from .base import NotificationProvider

if TYPE_CHECKING:
    from module.models.config import NotificationProvider as ProviderConfig


class PluginNotifier(NotificationProvider):
    """Adapt a plugin :class:`ab_sdk.notify.Notifier` to the host provider interface.

    The host still handles template rendering and the poster URL; the plugin gets the
    rendered message.
    """

    def __init__(self, config: ProviderConfig, notifier: Notifier) -> None:
        super().__init__(config)
        self._notifier = notifier

    async def send(self, notification: Notification) -> bool:
        return await self._notifier.send(
            NotificationMessage(
                kind="episode",
                title=notification.official_title,
                body=self._format_message(notification),
                official_title=notification.official_title,
                season=notification.season,
                episode=notification.episode,
                poster_url=self._poster_url(notification),
            )
        )

    async def _deliver_text(self, title: str, body: str) -> bool:
        return await self._notifier.send(
            NotificationMessage(kind="event", title=title, body=body)
        )

    async def test(self) -> tuple[bool, str]:
        return await self._notifier.test()


def build_provider(config: ProviderConfig) -> NotificationProvider | None:
    """Construct a provider instance; None if ``type`` isn't registered."""
    # Match as-is first (plugin ids may have capitals), then lowercased for old
    # built-in provider configs
    entries = get_registry().providers(points.NOTIFIER)
    entry = entries.get(config.type) or entries.get(config.type.lower())
    if entry is None:
        return None
    impl = entry.factory()
    if entry.plugin_id == CORE:
        # Built-in: impl is a NotificationProvider subclass taking the whole config
        return impl(config)
    # extra = unknown fields + declared fields that were filled in (group, icon etc.
    # are also Bark fields, so not in model_extra once declared); type/enabled/
    # template are handled by the host and left out.
    # Declared fields are read by alias (token, url...), expanding $VAR like built-ins
    unknown = config.model_extra or {}
    declared = config.model_dump(
        by_alias=True,
        exclude_none=True,
        exclude={"type", "enabled", "template", *unknown},
    )
    expanded = {k: getattr(config, k) for k in declared}
    extra = {k: v for k, v in expanded.items() if v != ""} | unknown
    settings = NotifierSettings(template=config.template, extra=extra)
    return PluginNotifier(config, impl(settings))

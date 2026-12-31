"""System event push text: ``describe()`` by default, rewritable by the
``message_template`` hook."""

import logging

from ab_sdk import points
from ab_sdk.notify import RenderedMessage
from module.notification.events import SystemEvent
from module.plugin.host import get_runner

logger = logging.getLogger(__name__)


async def render_event(event: SystemEvent, channel: str) -> tuple[str, str]:
    """Return the (title, body) to push to ``channel``.

    Identical to ``event.describe()`` when no plugin hooks ``message_template``; if a
    hook fails, times out or returns a non-``RenderedMessage``, the previous step's
    result is kept (and counts toward that plugin's circuit breaker).
    """
    title, body = event.describe()
    runner = get_runner()
    if runner is None:
        return title, body
    try:
        message = await runner.transform(
            points.MESSAGE_TEMPLATE,
            RenderedMessage(title, body),
            event,
            channel,
            expect=RenderedMessage,
        )
    except Exception:
        # A single hook's failure is already isolated in the runner; this catches errors
        # of the runtime itself (e.g. extension point not declared): a template must
        # never stop a notification from being sent
        logger.warning(
            "[Notification] Failed to render template, using default", exc_info=True
        )
        return title, body
    return message.title, message.body

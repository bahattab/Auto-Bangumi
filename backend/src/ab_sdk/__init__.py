"""AutoBangumi plugin SDK.

Third-party plugins should import only ``ab_sdk``, never ``module.*``: the latter is
host internals that may be refactored anytime. ``ab_sdk`` follows semantic versioning
by ``SDK_VERSION`` (0.x during 4.0, breaking changes allowed; 1.0 frozen in 4.1).
"""

from . import points
from .config import secret_field
from .context import KeyValueStore, PluginContext
from .events import Event, PluginDisabled, PluginLoaded
from .hooks import Verdict, hook, provider, subscribe
from .plugin import Plugin

SDK_VERSION = "0.6.0"

__all__ = [
    "SDK_VERSION",
    "Event",
    "KeyValueStore",
    "Plugin",
    "PluginContext",
    "PluginDisabled",
    "PluginLoaded",
    "Verdict",
    "hook",
    "points",
    "provider",
    "secret_field",
    "subscribe",
]

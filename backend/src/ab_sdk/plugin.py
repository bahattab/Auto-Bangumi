from typing import ClassVar, Generic, TypeVar, cast

from pydantic import BaseModel

from .context import PluginContext

ConfigT = TypeVar("ConfigT", bound=BaseModel, default=BaseModel)


class Plugin(Generic[ConfigT]):
    """Base class of plugin entry points.

    Subclasses may declare ``config_model`` (pydantic) for the host to validate user
    config and generate the WebUI form; subclass ``Plugin[Model]`` for a typed
    ``self.config``. Declare extensions with ``@hook`` / ``@provider`` /
    ``@subscribe`` methods.

    Lifecycle: host constructs the instance (with ctx) → ``await setup()`` → run →
    ``await teardown()``. On config change the plugin is torn down and rebuilt.
    """

    config_model: ClassVar[type[BaseModel] | None] = None

    def __init__(self, ctx: PluginContext) -> None:
        self.ctx = ctx

    @property
    def config(self) -> ConfigT:
        """Config validated by ``config_model``; raises if none is declared."""
        if self.ctx.config is None:
            raise RuntimeError(f"{type(self).__name__} declares no config_model")
        return cast(ConfigT, self.ctx.config)

    async def setup(self) -> None:
        """Called once after loading. Raising marks the plugin errored (skipped)."""

    async def teardown(self) -> None:
        """Called once before unloading to release connections, cancel tasks, etc."""

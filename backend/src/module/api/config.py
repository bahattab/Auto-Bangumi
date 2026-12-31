import asyncio
import logging
from collections.abc import Callable

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from module.conf import settings
from module.core import AppContext
from module.models import APIResponse, Config
from module.models.config import NotificationProvider
from module.parser.analyser.llm import LLMParser
from module.plugin.secrets import mask_options, restore_options
from module.security.api import UNAUTHORIZED, get_current_user

from .deps import get_context

router = APIRouter(
    prefix="/config", tags=["config"], dependencies=[Depends(get_current_user)]
)

logger = logging.getLogger(__name__)

_SENSITIVE_KEYS = ("password", "api_key", "token", "secret")
_MASK = "********"


# Fields declared by the notification channel model; other fields are a plugin
# channel's own config, with no schema to tell which are secrets, so like schema-less
# plugin options they are all treated as secrets
_PROVIDER_FIELDS = frozenset(
    f.alias or k for k, f in NotificationProvider.model_fields.items()
)

Sensitive = Callable[[str], bool]


def _is_sensitive(key: str) -> bool:
    return any(s in key.lower() for s in _SENSITIVE_KEYS)


def _is_provider_secret(key: str) -> bool:
    return _is_sensitive(key) or key not in _PROVIDER_FIELDS


def _sanitize_dict(d: dict, sensitive: Sensitive = _is_sensitive) -> dict:
    """Recursively mask string values whose keys contain sensitive keywords."""
    result: dict = {}
    for k, v in d.items():
        if isinstance(v, dict):
            result[k] = _sanitize_dict(v, sensitive)
        elif isinstance(v, list):
            result[k] = [
                _sanitize_dict(item, sensitive) if isinstance(item, dict) else item
                for item in v
            ]
        elif isinstance(v, str) and v and sensitive(k):
            # Do not mask empty values: otherwise fields with no password set would
            # always show phantom masks in the frontend, and users would think a
            # password was saved (and might repeatedly "delete and save" because of it).
            result[k] = _MASK
        else:
            result[k] = v
    return result


class MaskRestoreError(ValueError):
    """The old value behind a masked secret cannot be reliably located (list items
    deleted/reordered while identity fields were changed too)."""


def _identity(d: dict, sensitive: Sensitive) -> tuple:
    """A list item's identity = all non-sensitive scalar fields (the sensitive ones are
    masked and cannot take part in matching)."""
    return tuple(
        sorted(
            (k, v)
            for k, v in d.items()
            if not isinstance(v, (dict, list)) and not sensitive(k)
        )
    )


def _contains_mask(value) -> bool:
    if isinstance(value, dict):
        return any(_contains_mask(v) for v in value.values())
    if isinstance(value, list):
        return any(_contains_mask(v) for v in value)
    return value == _MASK


def _restore_masked_list(
    incoming: list, current: list, sensitive: Sensitive = _is_sensitive
) -> None:
    """Match list items by identity, then restore each one's masked secrets.

    Restoring masks blindly by index is wrong: after deleting notification channel 0,
    the ``********`` of the surviving channel would take its value from the deleted
    one, silently corrupting the secret and losing the original forever. Only items
    containing masks need pairing (new items carry plaintext secrets; they neither
    take part nor may claim candidates). An unchanged length is treated as an in-place
    edit: same index with same identity -> unique identity (detects reordering) ->
    fall back to index. A changed length (add/delete) accepts only unique identity
    matches: any masked item whose source cannot be uniquely located, including "two
    items with identical identity, one of them deleted", raises an error; never guess.
    """
    masked = [
        i
        for i, item in enumerate(incoming)
        if isinstance(item, dict) and _contains_mask(item)
    ]
    if not masked:
        return
    unconsumed = {j for j, item in enumerate(current) if isinstance(item, dict)}
    matched: dict[int, int] = {}

    def match_unique_identity(i: int) -> None:
        candidates = [
            j
            for j in unconsumed
            if _identity(current[j], sensitive) == _identity(incoming[i], sensitive)
        ]
        if len(candidates) == 1:
            matched[i] = candidates[0]
            unconsumed.discard(candidates[0])

    if len(incoming) == len(current):
        for i in masked:
            if i in unconsumed and _identity(incoming[i], sensitive) == _identity(
                current[i], sensitive
            ):
                matched[i] = i
                unconsumed.discard(i)
        for i in masked:
            if i not in matched:
                match_unique_identity(i)
        for i in masked:
            if i not in matched and i in unconsumed:
                matched[i] = i
                unconsumed.discard(i)
    else:
        for i in masked:
            match_unique_identity(i)

    for i in masked:
        if i in matched:
            _restore_masked(incoming[i], current[matched[i]], sensitive)
        else:
            raise MaskRestoreError(
                f"cannot determine which stored entry list item #{i} refers to; "
                "re-enter its secret value and save again"
            )


def _restore_masked(
    incoming: dict, current: dict, sensitive: Sensitive = _is_sensitive
) -> dict:
    """Replace masked sentinel values with real values from current config."""
    for k, v in incoming.items():
        if isinstance(v, dict) and isinstance(current.get(k), dict):
            _restore_masked(v, current[k], sensitive)
        elif isinstance(v, list) and isinstance(current.get(k), list):
            _restore_masked_list(v, current[k], sensitive)
        elif v == _MASK and sensitive(k):
            incoming[k] = current.get(k, v)
    return incoming


def _plugin_schemas(ctx: AppContext) -> dict[str, dict | None]:
    return {status.id: status.config_schema for status in ctx.plugins.statuses()}


@router.get("/get")
async def get_config(ctx: AppContext = Depends(get_context)):
    """Return the current configuration with sensitive fields masked."""
    config = settings.model_dump()
    schemas = _plugin_schemas(ctx)
    options = config["plugins"]["options"]
    for plugin_id, plugin_options in options.items():
        options[plugin_id] = mask_options(plugin_options, schemas.get(plugin_id))
    notification = config["notification"]
    notification["providers"] = [
        _sanitize_dict(p, _is_provider_secret) for p in notification["providers"]
    ]
    return _sanitize_dict(config)


@router.patch("/update", response_model=APIResponse)
async def update_config(config: Config, ctx: AppContext = Depends(get_context)):
    """Persist and reload configuration from the supplied payload."""
    try:
        config_dict = config.model_dump()
        current = settings.model_dump()
        schemas = _plugin_schemas(ctx)
        current_options = current.get("plugins", {}).get("options", {})
        options = config_dict["plugins"]["options"]
        for plugin_id, plugin_options in options.items():
            options[plugin_id] = restore_options(
                plugin_options,
                current_options.get(plugin_id, {}),
                schemas.get(plugin_id),
            )
        _restore_masked_list(
            config_dict["notification"]["providers"],
            current.get("notification", {}).get("providers", []),
            _is_provider_secret,
        )
        config_dict = _restore_masked(config_dict, current)
        # settings.save() does synchronous file I/O; keep it off the event loop.
        await asyncio.to_thread(settings.save, config_dict=config_dict)
        # reload_settings reloads from disk, resets the shared HTTP client,
        # rebuilds notifications, and re-applies the RSS/rename loops.
        await ctx.reload_settings()
        logger.info("Config updated")
        return JSONResponse(
            status_code=200,
            content={
                "msg_en": "Update config successfully.",
                "msg_zh": "更新配置成功。",
            },
        )
    except MaskRestoreError as e:
        logger.warning(e)
        return JSONResponse(
            status_code=400,
            content={
                "msg_en": str(e),
                "msg_zh": "无法恢复被掩码的密钥来源，请重新输入该密钥后再保存。",
            },
        )
    except Exception as e:
        logger.warning(e)
        return JSONResponse(
            status_code=406,
            content={"msg_en": "Update config failed.", "msg_zh": "更新配置失败。"},
        )


class LLMModelsRequest(BaseModel):
    provider: str = "openai"
    api_key: str = ""
    base_url: str = ""


class LLMModelsResponse(BaseModel):
    models: list[str]


@router.post(
    "/llm/models",
    response_model=LLMModelsResponse,
)
async def list_llm_models(req: LLMModelsRequest):
    """Fetch the list of available models for the selected LLM provider.

    If the key in the form is masked (the user did not change the saved key), fall
    back to the saved value.
    """
    api_key = req.api_key
    if not api_key or api_key == _MASK:
        # Get the saved key per provider (providers[id] override -> flat field fallback)
        api_key, _, _ = settings.llm.effective(req.provider)
    if not api_key:
        raise HTTPException(status_code=400, detail="LLM API key is required")
    try:
        parser = LLMParser(
            api_key=api_key,
            provider=req.provider,
            base_url=req.base_url,
            timeout=10.0,
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    try:
        models = await parser.list_models()
    except Exception as e:
        # SDK exception types vary by provider; details go to the log, the response
        # keeps generic wording
        logger.warning("LLM model list fetch failed (%s): %s", req.provider, e)
        raise HTTPException(
            status_code=502,
            detail="Failed to fetch the model list from the provider",
        ) from e
    finally:
        await parser.aclose()
    return LLMModelsResponse(models=models)

"""base_url presets for Chinese providers (pure data, all reusing OpenAIAdapter).

These providers' subscriptions (Coding Plan etc.) are all "issue an API Key +
OpenAI-compatible endpoint", with no OAuth; presets only save users from copying
base_url by hand. Mainland and international endpoints are listed separately
(Zhipu Coding Plan keys work only on the coding endpoint, not interchangeable
with regular v4).

Endpoints verified: 2026-07 (sources: official docs / Claude Code setup guides).
"""

from dataclasses import dataclass

from .base import ProviderInfo
from .builtin import OpenAIAdapter


@dataclass(frozen=True)
class ProviderPreset:
    id: str
    display_name: str
    base_url: str
    default_model: str
    supports_json_schema: bool = True


PRESETS: tuple[ProviderPreset, ...] = (
    ProviderPreset(
        id="zai",
        display_name="Zhipu GLM (Z.ai International)",
        base_url="https://api.z.ai/api/paas/v4",
        default_model="glm-4.7",
    ),
    ProviderPreset(
        id="zai-cn",
        display_name="Zhipu GLM (China Coding Plan)",
        base_url="https://open.bigmodel.cn/api/coding/paas/v4",
        default_model="glm-4.7",
    ),
    ProviderPreset(
        id="minimax",
        display_name="MiniMax (International)",
        base_url="https://api.minimax.io/v1",
        default_model="MiniMax-M2.5",
        supports_json_schema=False,
    ),
    ProviderPreset(
        id="minimax-cn",
        display_name="MiniMax (China)",
        base_url="https://api.minimaxi.com/v1",
        default_model="MiniMax-M2.5",
        supports_json_schema=False,
    ),
    ProviderPreset(
        id="deepseek",
        display_name="DeepSeek",
        base_url="https://api.deepseek.com",
        default_model="deepseek-v4-flash",
        supports_json_schema=False,
    ),
    ProviderPreset(
        id="kimi",
        display_name="Moonshot Kimi (International)",
        base_url="https://api.moonshot.ai/v1",
        default_model="kimi-k2.5",
    ),
    ProviderPreset(
        id="kimi-cn",
        display_name="Moonshot Kimi (China)",
        base_url="https://api.moonshot.cn/v1",
        default_model="kimi-k2.5",
    ),
)


def _make_adapter(preset: ProviderPreset) -> type[OpenAIAdapter]:
    info = ProviderInfo(
        id=preset.id,
        display_name=preset.display_name,
        auth_kind="api_key",
        builtin=False,
        needs_base_url=True,
        preset_base_url=preset.base_url,
        default_model=preset.default_model,
        supports_json_schema=preset.supports_json_schema,
    )
    class_name = f"{preset.id.replace('-', '_').title().replace('_', '')}PresetAdapter"
    return type(class_name, (OpenAIAdapter,), {"info": info})


PRESET_ADAPTERS: dict[str, type[OpenAIAdapter]] = {
    preset.id: _make_adapter(preset) for preset in PRESETS
}

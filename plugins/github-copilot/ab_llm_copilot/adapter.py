"""GitHub Copilot subscription adapter (device flow -> OpenAI-compatible endpoint).

⚠️ Use at your own risk: Copilot's internal endpoint is for official clients only;
third-party calls may violate GitHub's terms and trigger abuse detection. A low
request volume reduces but does not remove the risk.

Flow (verified 2026-07):
1. Device flow: POST github.com/login/device/code -> show user_code; the server
   polls login/oauth/access_token for a long-lived ``ghu_`` token.
2. Before calls, exchange ``ghu_`` for a short-lived Copilot token (~30min,
   proactively refreshed): GET api.github.com/copilot_internal/v2/token.
3. Inference uses api.githubcopilot.com/chat/completions (OpenAI-compatible) with
   editor-like headers. Structured output relies on tool-calling as a fallback.
"""

import json
import time

from module.parser.analyser.providers.base import (
    AdapterContext,
    AuthChallenge,
    AuthExpiredError,
    LLMProviderAdapter,
    ProviderInfo,
    TokenSet,
)
from module.parser.analyser.providers.schema import DEFAULT_PROMPT, EPISODE_JSON_SCHEMA

CLIENT_ID = "Iv1.b507a08c87ecfe98"  # Public VS Code Copilot application
DEVICE_CODE_URL = "https://github.com/login/device/code"
ACCESS_TOKEN_URL = "https://github.com/login/oauth/access_token"
COPILOT_TOKEN_URL = "https://api.github.com/copilot_internal/v2/token"
API_BASE = "https://api.githubcopilot.com"
DEFAULT_MODEL = "gpt-4o"

# Headers mimicking the VS Code Copilot client (values drift across versions; keep
# them configurable).
_EDITOR_HEADERS = {
    "Editor-Version": "vscode/1.95.0",
    "Editor-Plugin-Version": "copilot-chat/0.22.0",
    "Copilot-Integration-Id": "vscode-chat",
    "User-Agent": "GithubCopilot/1.155.0",
}

_EPISODE_TOOL = {
    "type": "function",
    "function": {
        "name": "emit_episode",
        "description": "Return the structured anime episode fields.",
        "parameters": EPISODE_JSON_SCHEMA,
    },
}


class GithubCopilotAdapter(LLMProviderAdapter):
    info = ProviderInfo(
        id="github-copilot",
        display_name="GitHub Copilot",
        auth_kind="device_code",
        builtin=False,
        default_model=DEFAULT_MODEL,
    )

    def __init__(self, ctx: AdapterContext) -> None:
        super().__init__(ctx)
        self.model = ctx.model or DEFAULT_MODEL
        self._http_client = ctx.build_http_client(ctx.timeout)
        # Short-lived cache of (copilot_token, expires_at)
        self._copilot_token: tuple[str, float] | None = None

    # ------------------------------------------------------------ device flow

    async def begin_auth(self) -> AuthChallenge:
        resp = await self._http_client.post(
            DEVICE_CODE_URL,
            data={"client_id": CLIENT_ID, "scope": "read:user"},
            headers={"Accept": "application/json"},
        )
        resp.raise_for_status()
        data = resp.json()
        # device_code is sensitive, so it is kept in state (server-side pending
        # storage, never sent to the frontend)
        state = json.dumps(
            {"device_code": data["device_code"], "interval": data.get("interval", 5)}
        )
        return AuthChallenge(
            method="device_code",
            user_code=data["user_code"],
            verification_uri=data["verification_uri"],
            expires_in=data.get("expires_in", 900),
            state=state,
        )

    async def complete_auth(self, state: str, user_input: str = "") -> TokenSet:
        """Poll the access_token endpoint once.

        The server-side polling loop calls this method once per iteration.
        """
        blob = json.loads(state)
        resp = await self._http_client.post(
            ACCESS_TOKEN_URL,
            data={
                "client_id": CLIENT_ID,
                "device_code": blob["device_code"],
                "grant_type": "urn:ietf:params:oauth:grant-type:device_code",
            },
            headers={"Accept": "application/json"},
        )
        resp.raise_for_status()
        data = resp.json()
        if "access_token" not in data:
            # authorization_pending / slow_down: tell the caller to keep polling
            raise AuthExpiredError(data.get("error", "authorization_pending"))
        return TokenSet(
            access_token=data["access_token"],  # long-lived ghu_ token
            account_label="GitHub Copilot",
        )

    async def refresh(self, tokens: TokenSet) -> TokenSet:
        # The ghu_ token itself is long-lived; the short-lived Copilot token is
        # refreshed in _ensure_copilot_token
        return tokens

    # ------------------------------------------------------------ inference

    async def _ensure_copilot_token(self, ghu_token: str) -> str:
        now = time.time()
        if self._copilot_token is not None and self._copilot_token[1] - 60 > now:
            return self._copilot_token[0]
        resp = await self._http_client.get(
            COPILOT_TOKEN_URL,
            headers={
                "Authorization": f"token {ghu_token}",
                "Accept": "application/json",
            },
        )
        resp.raise_for_status()
        data = resp.json()
        token = data["token"]
        expires_at = float(data.get("expires_at", now + 1500))
        self._copilot_token = (token, expires_at)
        return token

    async def parse(self, raw: str) -> dict | None:
        tokens = await self.ctx.credentials.load()
        if tokens is None or not tokens.access_token:
            raise AuthExpiredError("GitHub Copilot is not connected")
        copilot_token = await self._ensure_copilot_token(tokens.access_token)
        resp = await self._http_client.post(
            f"{API_BASE}/chat/completions",
            headers={
                "Authorization": f"Bearer {copilot_token}",
                "Content-Type": "application/json",
                **_EDITOR_HEADERS,
            },
            json={
                "model": self.model,
                "messages": [
                    {"role": "system", "content": DEFAULT_PROMPT},
                    {"role": "user", "content": raw},
                ],
                "tools": [_EPISODE_TOOL],
                "tool_choice": {
                    "type": "function",
                    "function": {"name": "emit_episode"},
                },
                "temperature": 0,
            },
        )
        if resp.status_code == 401:
            self._copilot_token = None
            raise AuthExpiredError("Copilot token rejected")
        resp.raise_for_status()
        data = resp.json()
        try:
            call = data["choices"][0]["message"]["tool_calls"][0]
            return json.loads(call["function"]["arguments"])
        except (KeyError, IndexError, json.JSONDecodeError):
            return None

    async def list_models(self) -> list[str]:
        tokens = await self.ctx.credentials.load()
        if tokens is None or not tokens.access_token:
            raise AuthExpiredError("GitHub Copilot is not connected")
        copilot_token = await self._ensure_copilot_token(tokens.access_token)
        resp = await self._http_client.get(
            f"{API_BASE}/models",
            headers={"Authorization": f"Bearer {copilot_token}", **_EDITOR_HEADERS},
        )
        resp.raise_for_status()
        data = resp.json()
        return sorted(m["id"] for m in data.get("data", []))

"""Subscription provider credential access + in-process auth generation counter.

- ``CredentialStore``: the only credential channel allowed to adapters (within the
  provider domain load/save/clear), opening the DB session-per-operation.
- ``auth_generation``: bumped on connect/disconnect (not on silent refresh);
  title_parser mixes it into the singleton key: "rebuild on account switch, no
  churn on refresh".
  AB is a single process, so an in-process counter suffices.
"""

from .base import TokenSet

_generations: dict[str, int] = {}


def auth_generation(provider_id: str) -> int:
    return _generations.get(provider_id, 0)


def bump_auth_generation(provider_id: str) -> None:
    _generations[provider_id] = auth_generation(provider_id) + 1


class CredentialStore:
    """Credential read/write handle of one provider (injected as
    AdapterContext.credentials)."""

    def __init__(self, provider_id: str) -> None:
        self.provider_id = provider_id

    async def load(self) -> TokenSet | None:
        # Deferred import breaks the database ↔ providers cycle (the database repo
        # depends on TokenSet from providers.base).
        from module.database import Database

        async with Database() as db:
            return await db.llm_credential.get(self.provider_id)

    async def save(self, tokens: TokenSet) -> None:
        """Persist credentials (including silent refresh, which doesn't bump
        generation)."""
        from module.database import Database

        async with Database() as db:
            await db.llm_credential.upsert(self.provider_id, tokens)

    async def clear(self) -> None:
        from module.database import Database

        async with Database() as db:
            await db.llm_credential.delete(self.provider_id)

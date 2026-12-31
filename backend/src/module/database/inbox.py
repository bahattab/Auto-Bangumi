"""Repository for notification center messages. Merge/dedup semantics: ``upsert``."""

import builtins
import logging

from sqlalchemy import update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlmodel import col, delete, func, select

from module.database.engine import rowcount
from module.models.inbox import InboxMessage, utcnow_iso

logger = logging.getLogger(__name__)

DEFAULT_KEEP = 500


class InboxDatabase:
    def __init__(self, session: AsyncSession):
        self.session = session

    async def upsert(
        self,
        *,
        kind: str,
        severity: str = "info",
        title: str = "",
        body: str = "",
        payload: str | None = None,
        dedup_key: str | None = None,
        once: bool = False,
        keep: int = DEFAULT_KEEP,
    ) -> InboxMessage | None:
        """Write a notification.

        - ``once=True``: skip and return None if a row with the same ``dedup_key``
          exists, read or not (e.g. "new version available" once per version).
        - Else, if an **unread** row with the same ``dedup_key`` exists: merge (count+1,
          refresh updated_at, newest content wins), so persistent faults don't spam.
        - Otherwise insert a new row and trim to the latest ``keep`` rows.
        """
        if dedup_key is not None:
            statement = select(InboxMessage).where(InboxMessage.dedup_key == dedup_key)
            if not once:
                statement = statement.where(col(InboxMessage.read) == False)  # noqa: E712
            result = await self.session.execute(statement)
            existing = result.scalars().first()
            if existing is not None:
                if once:
                    return None
                existing.count += 1
                existing.severity = severity
                existing.title = title
                existing.body = body
                existing.payload = payload
                existing.updated_at = utcnow_iso()
                self.session.add(existing)
                await self.session.commit()
                return existing

        message = InboxMessage(
            kind=kind,
            severity=severity,
            title=title,
            body=body,
            payload=payload,
            dedup_key=dedup_key,
        )
        self.session.add(message)
        await self.session.commit()
        await self.prune(keep=keep)
        return message

    async def list(
        self, unread_only: bool = False, limit: int = 50, offset: int = 0
    ) -> builtins.list[InboxMessage]:
        statement = select(InboxMessage)
        if unread_only:
            statement = statement.where(col(InboxMessage.read) == False)  # noqa: E712
        statement = (
            statement.order_by(
                col(InboxMessage.updated_at).desc(),
                col(InboxMessage.id).desc(),
            )
            .limit(limit)
            .offset(offset)
        )
        result = await self.session.execute(statement)
        return list(result.scalars().all())

    async def count_all(self, unread_only: bool = False) -> int:
        statement = select(func.count()).select_from(InboxMessage)
        if unread_only:
            statement = statement.where(col(InboxMessage.read) == False)  # noqa: E712
        result = await self.session.execute(statement)
        return int(result.scalar_one())

    async def unread_count(self) -> int:
        return await self.count_all(unread_only=True)

    async def latest_id(self) -> int:
        result = await self.session.execute(
            select(func.max(InboxMessage.id)).select_from(InboxMessage)
        )
        return int(result.scalar_one() or 0)

    async def mark_read(self, message_id: int) -> bool:
        message = await self.session.get(InboxMessage, message_id)
        if message is None:
            return False
        message.read = True
        self.session.add(message)
        await self.session.commit()
        return True

    async def mark_all_read(self) -> int:
        result = await self.session.execute(
            update(InboxMessage)
            .where(col(InboxMessage.read) == False)  # noqa: E712
            .values(read=True)
        )
        await self.session.commit()
        return int(rowcount(result) or 0)

    async def delete(self, message_id: int) -> bool:
        message = await self.session.get(InboxMessage, message_id)
        if message is None:
            return False
        await self.session.delete(message)
        await self.session.commit()
        return True

    async def clear(self) -> int:
        result = await self.session.execute(delete(InboxMessage))
        await self.session.commit()
        return int(rowcount(result) or 0)

    async def prune(self, keep: int = DEFAULT_KEEP) -> int:
        """Delete old messages beyond the latest ``keep``; return the number deleted."""
        stale_ids_stmt = (
            select(InboxMessage.id)
            .order_by(
                col(InboxMessage.updated_at).desc(),
                col(InboxMessage.id).desc(),
            )
            .offset(keep)
        )
        result = await self.session.execute(stale_ids_stmt)
        stale_ids = list(result.scalars().all())
        if not stale_ids:
            return 0
        await self.session.execute(
            delete(InboxMessage).where(col(InboxMessage.id).in_(stale_ids))
        )
        await self.session.commit()
        return len(stale_ids)

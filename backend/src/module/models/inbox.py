"""In-app notification (notification center) message model.

One row = one notification. ``kind`` + JSON ``payload`` let the frontend render
localized text; ``title``/``body`` hold the English fallback from ``describe()``
(shown as-is for unknown kinds).
Timestamps follow RSSItem: UTC ISO-8601 strings (lexical order = time order).
"""

from datetime import UTC, datetime

from sqlmodel import Field, SQLModel


def utcnow_iso() -> str:
    return datetime.now(UTC).isoformat()


class InboxMessage(SQLModel, table=True):
    id: int = Field(default=None, primary_key=True)
    kind: str = Field(default="", index=True)
    severity: str = Field(default="info")  # info | warning | error
    title: str = Field(default="")
    body: str = Field(default="")
    payload: str | None = Field(default=None)  # JSON string
    dedup_key: str | None = Field(default=None, index=True)
    read: bool = Field(default=False, index=True)
    count: int = Field(default=1)  # Merge count (unread repeats of same dedup_key)
    created_at: str = Field(default_factory=utcnow_iso)
    updated_at: str = Field(default_factory=utcnow_iso)

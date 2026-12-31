"""Model of the aria2 gid <-> bangumi mapping table.

aria2 has no equivalent of qBittorrent tags/categories, so only a local record
can map a download task's gid back to bangumi_id (for offset lookup after
resume), a fake category (for torrents_info filtering) and dedup_key ("added").
"""

from datetime import UTC, datetime

from sqlmodel import Field, SQLModel


class Aria2Gid(SQLModel, table=True):
    """Local mapping of aria2 task (gid) to bangumi / category / dedup key."""

    __tablename__ = "aria2_gid"

    # Different aria2 instances may assign the same gid; the key includes instance
    downloader_id: str = Field(primary_key=True)
    gid: str = Field(primary_key=True)
    bangumi_id: int | None = Field(default=None, foreign_key="bangumi.id")
    category: str | None = None
    dedup_key: str | None = Field(default=None, index=True)
    renamed_paths: str | None = None
    rename_intent: str | None = None
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))

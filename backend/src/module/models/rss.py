from sqlmodel import Field, SQLModel


class RSSItem(SQLModel, table=True):
    id: int = Field(default=None, primary_key=True, alias="id")
    name: str | None = Field(default=None, alias="name")
    url: str = Field(default="https://mikanani.me", alias="url", index=True)
    aggregate: bool = Field(default=False, alias="aggregate")
    parser: str = Field(default="mikan", alias="parser")
    enabled: bool = Field(default=True, alias="enabled")
    connection_status: str | None = Field(default=None, alias="connection_status")
    last_checked_at: str | None = Field(default=None, alias="last_checked_at")
    last_error: str | None = Field(default=None, alias="last_error")
    # Inherited by rules created from this feed; empty means the default instance
    downloader_id: str | None = Field(default=None, alias="downloader_id")


class RSSUpdate(SQLModel):
    name: str | None = Field(default=None, alias="name")
    url: str | None = Field(default="https://mikanani.me", alias="url")
    aggregate: bool | None = Field(default=True, alias="aggregate")
    parser: str | None = Field(default="mikan", alias="parser")
    enabled: bool | None = Field(default=True, alias="enabled")
    downloader_id: str | None = Field(default=None, alias="downloader_id")

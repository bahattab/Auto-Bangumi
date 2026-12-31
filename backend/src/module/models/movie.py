from sqlmodel import Field, SQLModel


class Movie(SQLModel, table=True):
    id: int = Field(default=None, primary_key=True)
    official_title: str = Field(
        default="official_title", alias="official_title", title="Movie title"
    )
    title_raw: str | None = Field(
        default=None, alias="title_raw", title="Raw movie title", index=True
    )
    year: int | None = Field(default=None, alias="year", title="Year")
    group_name: str | None = Field(
        default=None, alias="group_name", title="Subtitle group"
    )
    dpi: str | None = Field(default=None, alias="dpi", title="Resolution")
    source: str | None = Field(default=None, alias="source", title="Source")
    subtitle: str | None = Field(default=None, alias="subtitle", title="Subtitle")
    poster_link: str | None = Field(
        default=None, alias="poster_link", title="Poster link"
    )
    rss_link: str | None = Field(default=None, alias="rss_link", title="RSS link")
    added: bool = Field(default=False, alias="added", title="Added")
    deleted: bool = Field(default=False, alias="deleted", title="Deleted", index=True)
    save_path: str | None = Field(default=None, alias="save_path", title="Save path")
    rule_name: str | None = Field(default=None, alias="rule_name", title="Rule name")
    filter: str = Field(default="", alias="filter", title="Filter")
    # Empty means the default downloader instance
    downloader_id: str | None = Field(
        default=None, alias="downloader_id", title="Downloader instance"
    )


class MovieUpdate(SQLModel):
    official_title: str | None = None
    title_raw: str | None = None
    year: int | None = None
    group_name: str | None = None
    dpi: str | None = None
    source: str | None = None
    subtitle: str | None = None
    poster_link: str | None = None
    rss_link: str | None = None
    save_path: str | None = None
    filter: str | None = None
    downloader_id: str | None = None

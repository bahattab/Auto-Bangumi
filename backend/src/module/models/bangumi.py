from dataclasses import dataclass

from pydantic import BaseModel
from sqlmodel import Field, SQLModel


class Bangumi(SQLModel, table=True):
    id: int = Field(default=None, primary_key=True)
    official_title: str = Field(
        default="official_title", alias="official_title", title="Official title"
    )
    year: str | None = Field(default=..., alias="year", title="Year")
    title_raw: str = Field(
        default="title_raw", alias="title_raw", title="Raw title", index=True
    )
    season: int = Field(default=1, alias="season", title="Season")
    season_raw: str | None = Field(default=..., alias="season_raw", title="Raw season")
    group_name: str | None = Field(
        default=..., alias="group_name", title="Subtitle group"
    )
    dpi: str | None = Field(default=..., alias="dpi", title="Resolution")
    source: str | None = Field(default=..., alias="source", title="Source")
    subtitle: str | None = Field(default=..., alias="subtitle", title="Subtitle")
    eps_collect: bool = Field(default=False, alias="eps_collect", title="Collected")
    episode_offset: int = Field(
        default=0, alias="episode_offset", title="Episode offset"
    )
    season_offset: int = Field(default=0, alias="season_offset", title="Season offset")
    filter: str = Field(default="720,\\d+-\\d+", alias="filter", title="Filter")
    rss_link: str = Field(default="", alias="rss_link", title="RSS link")
    poster_link: str | None = Field(
        default=..., alias="poster_link", title="Poster link"
    )
    added: bool = Field(default=False, alias="added", title="Added")
    rule_name: str | None = Field(default=..., alias="rule_name", title="Rule name")
    save_path: str | None = Field(default=..., alias="save_path", title="Save path")
    deleted: bool = Field(default=False, alias="deleted", title="Deleted", index=True)
    archived: bool = Field(
        default=False, alias="archived", title="Archived", index=True
    )
    air_weekday: int | None = Field(
        default=None, alias="air_weekday", title="Air weekday"
    )
    weekday_locked: bool = Field(
        default=False, alias="weekday_locked", title="Air weekday locked"
    )
    needs_review: bool = Field(
        default=False, alias="needs_review", title="Needs review"
    )
    needs_review_reason: str | None = Field(
        default=None, alias="needs_review_reason", title="Review reason"
    )
    suggested_season_offset: int | None = Field(
        default=None, alias="suggested_season_offset", title="Suggested season offset"
    )
    suggested_episode_offset: int | None = Field(
        default=None, alias="suggested_episode_offset", title="Suggested episode offset"
    )
    title_aliases: str | None = Field(
        default=None, alias="title_aliases", title="Title aliases"
    )  # JSON list: ["alt_title_1", "alt_title_2"]
    preferred_group: str | None = Field(
        default=None, alias="preferred_group", title="Preferred group"
    )
    preferred_resolution: str | None = Field(
        default=None, alias="preferred_resolution", title="Preferred resolution"
    )
    episode_type: str = Field(
        default="episode", alias="episode_type", title="Episode type"
    )  # "episode" | "movie" | "special"
    # Empty means the default downloader instance (plugins.slots.downloader)
    downloader_id: str | None = Field(
        default=None, alias="downloader_id", title="Downloader instance"
    )


class BangumiUpdate(SQLModel):
    official_title: str = Field(
        default="official_title", alias="official_title", title="Official title"
    )
    year: str | None = Field(default=..., alias="year", title="Year")
    title_raw: str = Field(default="title_raw", alias="title_raw", title="Raw title")
    season: int = Field(default=1, alias="season", title="Season")
    season_raw: str | None = Field(default=..., alias="season_raw", title="Raw season")
    group_name: str | None = Field(
        default=..., alias="group_name", title="Subtitle group"
    )
    dpi: str | None = Field(default=..., alias="dpi", title="Resolution")
    source: str | None = Field(default=..., alias="source", title="Source")
    subtitle: str | None = Field(default=..., alias="subtitle", title="Subtitle")
    eps_collect: bool = Field(default=False, alias="eps_collect", title="Collected")
    episode_offset: int = Field(
        default=0, alias="episode_offset", title="Episode offset"
    )
    season_offset: int = Field(default=0, alias="season_offset", title="Season offset")
    filter: str = Field(default="720,\\d+-\\d+", alias="filter", title="Filter")
    rss_link: str = Field(default="", alias="rss_link", title="RSS link")
    poster_link: str | None = Field(
        default=..., alias="poster_link", title="Poster link"
    )
    added: bool = Field(default=False, alias="added", title="Added")
    rule_name: str | None = Field(default=..., alias="rule_name", title="Rule name")
    save_path: str | None = Field(default=..., alias="save_path", title="Save path")
    downloader_id: str | None = Field(
        default=None, alias="downloader_id", title="Downloader instance"
    )
    deleted: bool = Field(default=False, alias="deleted", title="Deleted")
    archived: bool = Field(default=False, alias="archived", title="Archived")
    air_weekday: int | None = Field(
        default=None, alias="air_weekday", title="Air weekday"
    )
    weekday_locked: bool = Field(
        default=False, alias="weekday_locked", title="Air weekday locked"
    )
    needs_review: bool = Field(
        default=False, alias="needs_review", title="Needs review"
    )
    needs_review_reason: str | None = Field(
        default=None, alias="needs_review_reason", title="Review reason"
    )
    title_aliases: str | None = Field(
        default=None, alias="title_aliases", title="Title aliases"
    )
    preferred_group: str | None = Field(
        default=None, alias="preferred_group", title="Preferred group"
    )
    preferred_resolution: str | None = Field(
        default=None, alias="preferred_resolution", title="Preferred resolution"
    )
    episode_type: str = Field(
        default="episode", alias="episode_type", title="Episode type"
    )  # "episode" | "movie" | "special"


class Notification(BaseModel):
    official_title: str = Field(default=..., alias="official_title", title="Title")
    season: int = Field(default=..., alias="season", title="Season")
    # int | float: half episodes such as recaps (12.5) keep the decimal (#667)
    episode: int | float = Field(default=..., alias="episode", title="Episode")
    poster_path: str | None = Field(
        default=None, alias="poster_path", title="Poster path"
    )


@dataclass(slots=True)
class Episode:
    title_en: str | None
    title_zh: str | None
    title_jp: str | None
    season: int
    season_raw: str
    episode: int
    sub: str | None
    group: str
    resolution: str | None
    source: str | None
    episode_type: str = "episode"  # "episode" | "movie" | "special"
    is_movie: bool = False

    def __post_init__(self) -> None:
        """Keep the legacy movie flag and the typed classifier in sync."""
        if self.is_movie:
            self.episode_type = "movie"
        elif self.episode_type == "movie":
            self.is_movie = True

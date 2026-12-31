"""Host ORM objects → read-only ``ab_sdk.ingest`` snapshots.

Plugins never touch database instances; hooks and Providers get frozen copies built
here.
"""

from ab_sdk.ingest import BangumiInfo, TorrentInfo
from module.models import Bangumi, Torrent


def torrent_info(torrent: Torrent) -> TorrentInfo:
    return TorrentInfo(
        name=torrent.name,
        url=torrent.url,
        homepage=torrent.homepage,
        rss_id=torrent.rss_id,
    )


def bangumi_info(bangumi: Bangumi) -> BangumiInfo:
    return BangumiInfo(
        id=bangumi.id,
        official_title=bangumi.official_title,
        title_raw=bangumi.title_raw,
        season=bangumi.season,
        group_name=bangumi.group_name,
        episode_type=bangumi.episode_type,
        rss_link=bangumi.rss_link or "",
        save_path=bangumi.save_path,
        filter=bangumi.filter or "",
    )

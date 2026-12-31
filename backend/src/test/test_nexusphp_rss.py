"""Regression tests for parsing torrentrss.php output from NexusPHP private trackers
(e.g. Audiences.me).

PT support relies on the generic RSS parsing path: when an item has an <enclosure>
(.torrent download URL containing a passkey), the enclosure is the download link and
<link> (details.php) the homepage; with linktype=dl and no enclosure, <link> itself is
the download URL.
"""

import xml.etree.ElementTree as ET

from module.network.site import rss_parser

NEXUSPHP_RSS_WITH_ENCLOSURE = """<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0">
<channel>
  <title>Audiences :: torrents</title>
  <link>https://audiences.me</link>
  <item>
    <title>[Sakurato] Kusuriya no Hitorigoto [21][AVC-8bit 1080p AAC][CHS]</title>
    <link>https://audiences.me/details.php?id=12345</link>
    <enclosure url="https://audiences.me/download.php?id=12345&amp;passkey=abc123" type="application/x-bittorrent" length="694157244"/>
    <guid>https://audiences.me/details.php?id=12345</guid>
    <pubDate>Sat, 04 Jul 2026 12:00:00 +0800</pubDate>
  </item>
</channel>
</rss>"""

NEXUSPHP_RSS_LINKTYPE_DL = """<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0">
<channel>
  <title>Audiences :: torrents</title>
  <link>https://audiences.me</link>
  <item>
    <title>[ANi] Boku no Hero Academia S07 - 08 [1080P][WEB-DL][AAC AVC][CHT]</title>
    <link>https://audiences.me/download.php?id=67890&amp;passkey=abc123</link>
    <guid>https://audiences.me/details.php?id=67890</guid>
    <pubDate>Sat, 04 Jul 2026 12:00:00 +0800</pubDate>
  </item>
</channel>
</rss>"""


def test_rss_parser_nexusphp_enclosure_yields_download_url() -> None:
    soup = ET.fromstring(NEXUSPHP_RSS_WITH_ENCLOSURE)
    results = rss_parser(soup)
    assert results == [
        (
            "[Sakurato] Kusuriya no Hitorigoto [21][AVC-8bit 1080p AAC][CHS]",
            "https://audiences.me/download.php?id=12345&passkey=abc123",
            "https://audiences.me/details.php?id=12345",
        )
    ]


def test_rss_parser_nexusphp_linktype_dl_uses_link_as_download_url() -> None:
    soup = ET.fromstring(NEXUSPHP_RSS_LINKTYPE_DL)
    results = rss_parser(soup)
    assert results == [
        (
            "[ANi] Boku no Hero Academia S07 - 08 [1080P][WEB-DL][AAC AVC][CHT]",
            "https://audiences.me/download.php?id=67890&passkey=abc123",
            "",
        )
    ]

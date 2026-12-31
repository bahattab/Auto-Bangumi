import argparse


def parse():
    parser = argparse.ArgumentParser(
        prog="Auto Bangumi",
        description="""
        Fully automatic anime downloader and organizer based on Mikan Project and
        qBittorrent. Subscribe to a series on Mikan Project and new episodes are
        followed automatically. Media servers such as Plex and Jellyfin recognize
        the resulting names and folders without scraping again.""",
    )

    parser.add_argument("-d", "--debug", action="store_true", help="debug mode")
    return parser.parse_args()

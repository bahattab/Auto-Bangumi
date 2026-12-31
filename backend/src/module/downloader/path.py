import logging
import re
from os import PathLike
from pathlib import PureWindowsPath
from typing import get_args

from ab_sdk import points
from ab_sdk.rename import CORE_ID, MediaFiles, MediaKind
from module.conf import PLATFORM, settings
from module.models import Bangumi, BangumiUpdate
from module.models.movie import Movie, MovieUpdate
from module.plugin import host as plugin_host

logger = logging.getLogger(__name__)

if PLATFORM == "Windows":
    # PLATFORM is a runtime config value, not the actual OS (`sys.platform`),
    # so the type checker can't special-case this branch: it checks both arms and
    # sees two incompatible bindings for the same name `Path`. Both classes
    # share the PurePath interface (.suffix/.parts/joining) used below.
    from pathlib import PureWindowsPath as Path
else:
    from pathlib import Path


_MEDIA_SUFFIXES = frozenset({".mp4", ".mkv"})
_SUBTITLE_SUFFIXES = frozenset({".ass", ".srt"})
_MEDIA_KINDS = get_args(MediaKind)

# Windows/qB reserved characters + control characters: in a path segment the
# downloader splits them into nested directories or drops text (qB truncates
# silently), so they must be replaced before joining paths (#721)
_ILLEGAL_PATH_CHARS_RE = re.compile(r'[<>:"/\\|?*\x00-\x1f]')


def sanitize_path_fragment(name: str) -> str:
    """Replace reserved characters in one path segment (folder or file name, without
    separators) with spaces.

    Extra whitespace collapses to one space; Windows disallows directory/file names
    ending in a dot or space, so those are stripped too. Idempotent: valid names are
    returned unchanged.
    """
    cleaned = _ILLEGAL_PATH_CHARS_RE.sub(" ", name)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    return cleaned.rstrip(". ")


class SuffixMediaFiles:
    """The host's ``media_files`` Provider: video vs subtitle by extension."""

    def classify(self, path: str) -> MediaKind:
        suffix = Path(path).suffix.lower()
        if suffix in _MEDIA_SUFFIXES:
            return "media"
        if suffix in _SUBTITLE_SUFFIXES:
            return "subtitle"
        return "ignore"


def check_files(files: list[dict]):
    # Fall back to the host implementation when the selected one is not registered
    # (plugin disabled or tripped)
    providers = plugin_host.get_registry().providers(points.MEDIA_FILES)
    core = providers[CORE_ID]
    entry = providers.get(settings.plugins.slots.media_files) or core
    names = [f["name"] for f in files]

    def classify(media_files: MediaFiles) -> list[MediaKind]:
        return [media_files.classify(name) for name in names]

    ok, kinds = plugin_host.call_sync(
        entry,
        points.MEDIA_FILES,
        classify,
        lambda result: all(kind in _MEDIA_KINDS for kind in result),
    )
    if not ok:
        # The plugin raised or returned an invalid category (counted towards the
        # breaker): classify with the host implementation this time
        kinds = classify(core.factory())
    media_list = [name for name, kind in zip(names, kinds) if kind == "media"]
    subtitle_list = [name for name, kind in zip(names, kinds) if kind == "subtitle"]
    return media_list, subtitle_list


def path_to_bangumi(
    save_path: PathLike[str] | str, torrent_name: str = "", root: str | None = None
):
    """``root`` is the download directory of the torrent's downloader instance; the
    default instance's if omitted."""
    # Use PureWindowsPath regardless of the host AB runs on: it accepts
    # both "\" and "/" separators, so a qBittorrent-on-Windows save_path
    # reaching a Linux AB still splits into segments correctly (#1016).
    save_parts = PureWindowsPath(save_path).parts
    download_parts = PureWindowsPath(root or settings.downloader.path).parts
    # Get bangumi name and season
    bangumi_name = ""
    season = 1
    for part in save_parts:
        if re.match(r"S\d+|[Ss]eason \d+", part):
            season = int(re.findall(r"\d+", part)[0])
        elif part not in download_parts:
            bangumi_name = part
    if not bangumi_name:
        bangumi_name = torrent_name
    return bangumi_name, season


def file_depth(file_path: PathLike[str] | str):
    return len(Path(file_path).parts)


def is_ep(file_path: PathLike[str] | str):
    return file_depth(file_path) <= 2


def _media_folder(data: Bangumi | BangumiUpdate | Movie | MovieUpdate) -> str:
    title = data.official_title or "Unknown Bangumi"
    folder = sanitize_path_fragment(f"{title} ({data.year})" if data.year else title)
    if folder:
        return folder
    # A title made only of reserved characters sanitizes to empty; such entries must
    # not all collapse into the same download directory
    return "Unknown Bangumi"


def gen_save_path(
    data: Bangumi | BangumiUpdate | Movie | MovieUpdate, root: str | None = None
) -> str:
    """Generate save path for a bangumi.

    ``root`` is the target instance's download directory; the default's if omitted.

    The save path uses the adjusted season number (season + season_offset)
    so files are saved directly to the correct season folder.

    Movies use a flat "Title (Year)" layout with no season subfolder, and
    specials/OVA/OAD land in "Season 0" (Jellyfin/Plex convention) instead of
    being interleaved with regular episodes.
    """
    folder = _media_folder(data)
    episode_type = getattr(data, "episode_type", "episode")
    if isinstance(data, (Movie, MovieUpdate)) or episode_type == "movie":
        # Movie/theatrical: Title (Year)/Title (Year).ext, no Season subdirectory
        return str(Path(root or settings.downloader.path) / folder)
    # Apply season_offset to get the adjusted season number for the folder
    adjusted_season = data.season + getattr(data, "season_offset", 0)
    # Season floor: at least 1 for regular episodes (offsetting to Season 0 makes
    # Plex/Jellyfin treat them as specials); only specials may land in season 0
    min_season = 0 if episode_type == "special" else 1
    if adjusted_season < min_season:
        adjusted_season = data.season
        logger.warning(
            f"Season offset would result in invalid season for {data.official_title}, using original season"
        )
    save_path = (
        Path(root or settings.downloader.path) / folder / f"Season {adjusted_season}"
    )
    return str(save_path)


def save_path_for(data: Bangumi | BangumiUpdate, root: str) -> str:
    """Save directory of a bangumi on a downloader instance.

    A stored directory under that instance's download directory is kept; otherwise it
    was built from another instance's (default instance switched, the rule's instance
    deleted, subscription pointing elsewhere) and is rebuilt from ``root``.
    PureWindowsPath comparison recognizes both ``\\`` and ``/`` separated paths.
    """
    if data.save_path and PureWindowsPath(data.save_path).is_relative_to(
        PureWindowsPath(root)
    ):
        return data.save_path
    return gen_save_path(data, root)


def rule_name(data: Bangumi):
    name = (
        f"[{data.group_name}] {data.official_title} S{data.season}"
        if settings.bangumi_manage.group_tag
        else f"{data.official_title} S{data.season}"
    )
    return name

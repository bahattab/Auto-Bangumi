import sys
from pathlib import Path

from .config import IMAGE_VERSION, VERSION, settings
from .log import LOG_PATH, setup_logger

TMDB_API = "32b19d6a05b512190a056fa4e747cbbc"
DATA_PATH = "sqlite:///data/data.db"
LEGACY_DATA_PATH = Path("data/data.json")
# 3.x only compares the minor version in the last line of version.info: it would take
# 4.x for 3.0 and rebuild the database. So 4.x keeps its own record and leaves
# version.info in its last 3.x state, which keeps a downgrade safe.
VERSION_PATH = Path("config/version_v4.info")
V3_VERSION_PATH = Path("config/version.info")
POSTERS_PATH = Path("data/posters")

PLATFORM = "Windows" if sys.platform == "win32" else "Unix"

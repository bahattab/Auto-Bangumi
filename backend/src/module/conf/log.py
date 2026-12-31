import atexit
import logging
from logging.handlers import QueueHandler, QueueListener, RotatingFileHandler
from pathlib import Path
from queue import SimpleQueue

from .config import settings

LOG_ROOT = Path("data")
LOG_PATH = LOG_ROOT / "log.txt"

# Upper limit of all logs: log.txt ≤ _MAX_BYTES plus _BACKUP_COUNT rotated backups,
# about (1 + _BACKUP_COUNT) * _MAX_BYTES in total.
_MAX_BYTES = 2 * 1024 * 1024
_BACKUP_COUNT = 3

_listener: QueueListener | None = None


def rotate_boot_log() -> None:
    """Rotate the log of the previous run into the backups (log.txt.1..N) at startup.

    A reset used to delete it, so every container restart or update lost the whole
    history, just when users need to see what happened before. Reusing
    RotatingFileHandler.doRollover keeps the naming and pruning identical to the
    rotation at run time (delay=True only renames and opens no file). A failed
    rotation (such as a backup on the volume still owned by root) only logs a
    warning and must not block startup.
    """
    try:
        if not LOG_PATH.exists() or LOG_PATH.stat().st_size == 0:
            return
        handler = RotatingFileHandler(
            LOG_PATH,
            maxBytes=_MAX_BYTES,
            backupCount=_BACKUP_COUNT,
            encoding="utf-8",
            delay=True,
        )
        try:
            handler.doRollover()
        finally:
            handler.close()
    except OSError as e:
        # logging is not configured yet: the lastResort handler prints WARNING to stderr
        logging.getLogger(__name__).warning("Boot log rotation failed: %s", e)


def setup_logger(level: int = logging.INFO, reset: bool = False):
    global _listener

    level = logging.DEBUG if settings.log.debug_enable else level
    LOG_ROOT.mkdir(exist_ok=True)

    if reset:
        rotate_boot_log()

    logging.addLevelName(logging.DEBUG, "DEBUG:")
    logging.addLevelName(logging.INFO, "INFO:")
    logging.addLevelName(logging.WARNING, "WARNING:")
    LOGGING_FORMAT = "[%(asctime)s] %(levelname)-8s  %(message)s"
    TIME_FORMAT = "%Y-%m-%d %H:%M:%S"
    formatter = logging.Formatter(LOGGING_FORMAT, datefmt=TIME_FORMAT)

    file_handler = RotatingFileHandler(
        LOG_PATH, maxBytes=_MAX_BYTES, backupCount=_BACKUP_COUNT, encoding="utf-8"
    )
    file_handler.setFormatter(formatter)

    stream_handler = logging.StreamHandler()
    stream_handler.setFormatter(formatter)

    log_queue: SimpleQueue = SimpleQueue()
    queue_handler = QueueHandler(log_queue)
    # QueueHandler.prepare() formats record.msg with the handler's formatter. Without
    # one it uses the default "%(levelname)s:%(name)s:%(message)s", which puts a
    # duplicate prefix such as "INFO::module.x:" on every line. "module: message" shows
    # the module once; the outer formatter adds the time and level.
    queue_handler.setFormatter(logging.Formatter("%(name)s: %(message)s"))

    _listener = QueueListener(
        log_queue, file_handler, stream_handler, respect_handler_level=True
    )
    _listener.start()
    atexit.register(_listener.stop)

    logging.basicConfig(
        level=level,
        handlers=[queue_handler],
        # A third-party library imported earlier (such as mcp) may have added a
        # handler to the root logger; basicConfig would then do nothing, silently,
        # and the log file would stay empty
        force=True,
    )

    # Quieten the HTTP request logs: httpx2 is this project's client; google-genai and
    # mcp still depend on the old httpx
    for name in ("httpx2", "httpx"):
        logging.getLogger(name).setLevel(logging.WARNING)

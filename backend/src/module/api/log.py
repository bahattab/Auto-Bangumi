import asyncio
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Response, status
from fastapi.responses import JSONResponse

from module.conf import LOG_PATH
from module.models import APIResponse
from module.security.api import get_current_user

router = APIRouter(
    prefix="/log", tags=["log"], dependencies=[Depends(get_current_user)]
)


_TAIL_BYTES = 512 * 1024  # 512 KB


def _read_file_tail(path: Path, budget: int) -> tuple[bytes, bool, int]:
    """Synchronously read the last budget bytes of a single file (dropping the
    partial first line).

    Returns (data, whether truncated, end offset of the file as read). The end offset
    is the starting point for SSE incremental reads. A file renamed by rotation
    between stat and open is treated as empty: raising would break GET /log and the
    whole SSE stream.
    """
    try:
        with open(path, "rb") as f:
            f.seek(0, 2)
            size = f.tell()
            if size > budget:
                f.seek(-budget, 2)
                data = f.read()
                end = f.tell()
                # Drop first partial line
                idx = data.find(b"\n")
                if idx != -1:
                    data = data[idx + 1 :]
                return data, True, end
            f.seek(0)
            data = f.read()
            return data, False, f.tell()
    except FileNotFoundError:
        return b"", False, 0


def _read_log_tail() -> tuple[bytes, int]:
    """Read the log tail, to be run in a thread pool via asyncio.to_thread.

    Right after rotation (RotatingFileHandler / startup rotation) log.txt is nearly
    empty; only when log.txt was read in full (not truncated) and budget remains is
    the tail of log.txt.1 prepended, so the UI does not show a "log suddenly emptied"
    cliff. Never prepend on a truncated read: the middle is already missing, and
    attaching an older backup would look like time jumping backwards.

    Returns (data, end offset read in log.txt).
    """
    data, truncated, end = _read_file_tail(LOG_PATH, _TAIL_BYTES)
    if truncated:
        return data, end
    remaining = _TAIL_BYTES - len(data)
    if remaining > 0:
        backup_data, _, _ = _read_file_tail(
            LOG_PATH.with_name(f"{LOG_PATH.name}.1"), remaining
        )
        data = backup_data + data
    return data, end


@router.get("", response_model=str)
async def get_log():
    if LOG_PATH.exists():
        # Up to 512 KB of sync file I/O; keep it off the event loop.
        data, _ = await asyncio.to_thread(_read_log_tail)
        return Response(data, media_type="text/plain")
    else:
        return Response("Log file not found", status_code=404)


# Log clear count. If the log grows past the old offset again after an in-place
# truncation and before the next SSE read, a size comparison cannot detect it;
# the SSE read cursor compares this count and resends the whole tail when it changes
_clear_generation = 0


def _clear_log_files() -> None:
    """Clear the log and delete the rotated backup, otherwise the concatenated read
    would bring old content back."""
    global _clear_generation
    LOG_PATH.write_text("")
    for backup in LOG_PATH.parent.glob(f"{LOG_PATH.name}.*"):
        backup.unlink(missing_ok=True)
    _clear_generation += 1


@router.post("/clear", response_model=APIResponse)
async def clear_log():
    if LOG_PATH.exists():
        # Truncating and deleting the backup are file I/O; run them in the thread
        # pool like get_log
        await asyncio.to_thread(_clear_log_files)
        return JSONResponse(
            status_code=200,
            content={"msg_en": "Log cleared successfully.", "msg_zh": "日志清除成功。"},
        )
    else:
        return JSONResponse(
            status_code=404,
            content={"msg_en": "Log file not found.", "msg_zh": "日志文件未找到。"},
        )

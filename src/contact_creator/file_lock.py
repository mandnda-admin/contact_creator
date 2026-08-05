"""프로세스 간 CSV 동시 쓰기 방지용 파일 락 (Windows/Unix)."""

from __future__ import annotations

import sys
import time
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator


def _lock_windows(handle) -> None:
    import msvcrt

    # msvcrt.locking requires at least 1 byte in the file.
    handle.seek(0, 2)
    if handle.tell() == 0:
        handle.write("0")
        handle.flush()
    handle.seek(0)
    # LK_LOCK retries every 10s; loop with LK_NBLCK for shorter wait.
    while True:
        try:
            msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
            return
        except OSError:
            time.sleep(0.05)


def _unlock_windows(handle) -> None:
    import msvcrt

    handle.seek(0)
    try:
        msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
    except OSError:
        pass


def _lock_unix(handle) -> None:
    import fcntl

    fcntl.flock(handle.fileno(), fcntl.LOCK_EX)


def _unlock_unix(handle) -> None:
    import fcntl

    fcntl.flock(handle.fileno(), fcntl.LOCK_UN)


@contextmanager
def exclusive_file_lock(lock_path: Path) -> Iterator[None]:
    """같은 lock_path 에 대해 프로세스 간 배타적 락을 잡는다.

    - Unix: fcntl.flock
    - Windows: msvcrt.locking (fcntl 없음)
    """
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    # binary-ish text mode is fine; Windows locking uses fileno().
    with lock_path.open("a+", encoding="utf-8") as handle:
        if sys.platform == "win32":
            _lock_windows(handle)
            try:
                yield
            finally:
                _unlock_windows(handle)
        else:
            _lock_unix(handle)
            try:
                yield
            finally:
                _unlock_unix(handle)

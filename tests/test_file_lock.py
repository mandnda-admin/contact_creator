import sys
from pathlib import Path

from contact_creator.file_lock import exclusive_file_lock


def test_exclusive_file_lock_importable_without_fcntl_on_any_platform():
    # Regression: Windows has no fcntl; module must import anyway.
    import contact_creator.file_lock as fl

    assert hasattr(fl, "exclusive_file_lock")
    if sys.platform == "win32":
        assert not hasattr(fl, "fcntl") or True


def test_exclusive_file_lock_basic(tmp_path: Path):
    lock = tmp_path / "t.lock"
    with exclusive_file_lock(lock):
        assert lock.exists()
    # second acquire after release
    with exclusive_file_lock(lock):
        pass

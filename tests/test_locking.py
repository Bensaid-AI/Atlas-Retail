import subprocess
import sys

import pytest

from retail_bi.locking import ConcurrentRunError, exclusive_lock


def test_other_process_is_excluded_and_lock_releases(tmp_path):
    path = tmp_path / "writer.lock"
    code = "from pathlib import Path; from retail_bi.locking import exclusive_lock; import sys;\nwith exclusive_lock(Path(sys.argv[1])): print('acquired')"
    with exclusive_lock(path):
        child = subprocess.run([sys.executable, "-c", code, str(path)], capture_output=True, text=True)
        assert child.returncode != 0
        assert "ConcurrentRunError" in child.stderr
    child = subprocess.run([sys.executable, "-c", code, str(path)], capture_output=True, text=True)
    assert child.returncode == 0, child.stderr


def test_lock_releases_on_exception(tmp_path):
    path = tmp_path / "writer.lock"
    with pytest.raises(ValueError):
        with exclusive_lock(path):
            raise ValueError("controlled failure")
    with exclusive_lock(path):
        pass

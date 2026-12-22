"""Exercise the real MO file lock with threads and independent processes.

No database is opened; only an isolated temporary SQLite URL identifies locks.
"""
import os
import subprocess
import sys
import tempfile
import types
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
config = types.ModuleType("app.core.config")
config.settings = types.SimpleNamespace(DB_ENGINE="sqlite", SQLITE_PATH=":memory:")
sys.modules["app.core.config"] = config

from fastapi import HTTPException
from sqlalchemy.engine import URL
from app.core.mo.write_lock import _request_lock, _acquire_file_lock

def db_for(path):
    url = URL.create("sqlite", database=str(Path(path).resolve()))
    return types.SimpleNamespace(get_bind=lambda: types.SimpleNamespace(url=url))

def try_lock(path, key):
    try:
        with _request_lock(db_for(path), key):
            return 200
    except HTTPException as exc:
        return exc.status_code

def child(path, key, crash=False):
    args = [sys.executable, __file__, "--child", str(path), key]
    if crash:
        args.append("--crash")
    result = subprocess.run(args, capture_output=True, text=True, timeout=15, check=True)
    return result.stdout.strip()

class WriteLockTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name) / "never-opened.db"

    def tearDown(self):
        self.tmp.cleanup()

    def test_thread_conflict_and_independent_report(self):
        with _request_lock(db_for(self.path), "report:1"):
            with ThreadPoolExecutor(max_workers=2) as pool:
                self.assertEqual(pool.submit(try_lock, self.path, "report:1").result(5), 409)
                self.assertEqual(pool.submit(try_lock, self.path, "report:2").result(5), 200)
        self.assertEqual(try_lock(self.path, "report:1"), 200)

    def test_cross_process_conflict_and_release(self):
        with _request_lock(db_for(self.path), "report:1"):
            self.assertEqual(child(self.path, "report:1"), "409")
            self.assertEqual(child(self.path, "report:2"), "200")
        self.assertEqual(child(self.path, "report:1"), "200")

    def test_exception_releases_lock(self):
        with self.assertRaisesRegex(RuntimeError, "injected"):
            with _request_lock(db_for(self.path), "report:1"):
                raise RuntimeError("injected")
        self.assertEqual(try_lock(self.path, "report:1"), 200)

    def test_process_exit_releases_lock(self):
        self.assertEqual(child(self.path, "report:1", crash=True), "locked")
        self.assertEqual(try_lock(self.path, "report:1"), 200)

    def test_unexpected_io_error_not_mapped_to_conflict(self):
        with patch("app.core.mo.write_lock._acquire_file_lock", side_effect=OSError("disk error")):
            with self.assertRaisesRegex(OSError, "disk error"):
                try_lock(self.path, "report:1")
        self.assertEqual(try_lock(self.path, "report:1"), 200)

if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "--child":
        path, key = sys.argv[2:4]
        if "--crash" in sys.argv:
            with _request_lock(db_for(path), key):
                print("locked", flush=True)
                os._exit(0)
        else:
            print(try_lock(path, key))
    else:
        unittest.main()

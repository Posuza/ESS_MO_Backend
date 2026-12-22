"""Native Python report lock tests; no database connection."""
import sys
import tempfile
import types
import unittest
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from fastapi import HTTPException
from sqlalchemy.engine import URL
from app.core.mo.write_lock import _request_lock, _locks

def db_for(path):
    url = URL.create("sqlite", database=str(path))
    return types.SimpleNamespace(get_bind=lambda: types.SimpleNamespace(url=url))

def try_lock(db, key):
    try:
        with _request_lock(db, key):
            return 200
    except HTTPException as exc:
        return exc.status_code

class WriteLockTests(unittest.TestCase):
    def setUp(self):
        self.db = db_for(Path(tempfile.gettempdir()) / "never-opened.db")

    def test_thread_conflict_and_independent_report(self):
        with _request_lock(self.db, "report:1"):
            with ThreadPoolExecutor(max_workers=2) as pool:
                self.assertEqual(pool.submit(try_lock, self.db, "report:1").result(5), 409)
                self.assertEqual(pool.submit(try_lock, self.db, "report:2").result(5), 200)
        self.assertEqual(try_lock(self.db, "report:1"), 200)
        self.assertEqual(len(_locks), 0)

    def test_exception_releases_lock(self):
        with self.assertRaisesRegex(RuntimeError, "injected"):
            with _request_lock(self.db, "report:1"):
                raise RuntimeError("injected")
        self.assertEqual(try_lock(self.db, "report:1"), 200)
        self.assertEqual(len(_locks), 0)

    def test_different_db_identity(self):
        other = db_for(Path(tempfile.gettempdir()) / "other.db")
        with _request_lock(self.db, "report:1"):
            self.assertEqual(try_lock(other, "report:1"), 200)

if __name__ == "__main__":
    unittest.main()

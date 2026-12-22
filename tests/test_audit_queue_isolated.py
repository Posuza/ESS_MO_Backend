import importlib.util
import pathlib
import sys
import threading
import time
import types
import unittest
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch

ROOT = pathlib.Path(__file__).resolve().parents[1]

def load(path, mocks):
    modules = {}
    for name, attrs in mocks.items():
        module = types.ModuleType(name)
        module.__dict__.update(attrs)
        modules[name] = module
    spec = importlib.util.spec_from_file_location("isolated_" + path.stem, path)
    module = importlib.util.module_from_spec(spec)
    with patch.dict(sys.modules, modules):
        spec.loader.exec_module(module)
    return module

class AuditTests(unittest.TestCase):
    def test_fifo_concurrency_failure(self):
        saved = []
        class Service:
            def create(self, payload):
                if payload.action == "fail":
                    raise RuntimeError("simulated outage")
                saved.append((payload.action, threading.get_ident()))
        audit = load(ROOT / "app/core/audit_logger.py", {
            "fastapi": {"Request": object},
            "app.schemas.audit_logs": {"AuditLogCreate": types.SimpleNamespace},
            "app.services.audit_logs": {"AuditLogService": Service},
        })
        def drain():
            deadline = time.monotonic() + 20
            while audit._audit_queue.unfinished_tasks and time.monotonic() < deadline:
                time.sleep(.01)
            self.assertEqual(audit._audit_queue.unfinished_tasks, 0)
        self.assertEqual(audit._audit_queue.maxsize, 5000)
        for i in range(100):
            audit.audit_logger.log(action=str(i))
        drain()
        self.assertEqual([a for a, _ in saved], list(map(str, range(100))))
        with ThreadPoolExecutor(max_workers=16) as pool:
            list(pool.map(lambda i: audit.audit_logger.log(action=f"event-{i}"), range(1000)))
        drain()
        self.assertEqual(len(saved), 1100)
        self.assertEqual(len(set(a for a, _ in saved)), 1100)
        self.assertEqual(len(set(t for _, t in saved)), 1)
        audit.audit_logger.log(action="fail")
        audit.audit_logger.log(action="recovered")
        drain()
        self.assertEqual(saved[-1][0], "recovered")

class MySQLTests(unittest.TestCase):
    def test_pool_reuse(self):
        from sqlalchemy import text
        settings = types.SimpleNamespace(DB_ENGINE="mysql", DB_HOST="127.0.0.1",
            DB_PORT=3306, DB_USER="ci_user", DB_PASSWORD="ci_password", DB_NAME="ci_test")
        db = load(ROOT / "app/core/db/engine.py", {"app.core.config": {"settings": settings}})
        try:
            ids = []
            for _ in range(100):
                with db.SessionLocal() as session:
                    ids.append(session.execute(text("SELECT CONNECTION_ID()")).scalar_one())
                self.assertEqual(db.engine.pool.checkedout(), 0)
            self.assertEqual(len(set(ids)), 1)
        finally:
            db.engine.dispose()

if __name__ == "__main__":
    unittest.main()

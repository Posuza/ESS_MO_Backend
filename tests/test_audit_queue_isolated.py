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
    spec = importlib.util.spec_from_file_location("isolated_" + path.parent.name + "_" + path.stem, path)
    module = importlib.util.module_from_spec(spec)
    missing = object()
    previous = {name: sys.modules.get(name, missing) for name in modules}
    sys.modules.update(modules)
    sys.modules[spec.name] = module
    try:
        spec.loader.exec_module(module)
    finally:
        for name, original in previous.items():
            if original is missing:
                sys.modules.pop(name, None)
            else:
                sys.modules[name] = original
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

    def test_real_audit_writes(self):
        from sqlalchemy import Column, String, Table, event, select, func
        settings = types.SimpleNamespace(DB_ENGINE="mysql", DB_HOST="127.0.0.1",
            DB_PORT=3306, DB_USER="ci_user", DB_PASSWORD="ci_password", DB_NAME="ci_test")
        db = load(ROOT / "app/core/db/engine.py", {"app.core.config": {"settings": settings}})
        Table("employees", db.Base.metadata, Column("employee_code", String(6), primary_key=True))
        model = load(ROOT / "app/models/audit_logs.py", {"app.core.orm": {"Base": db.Base}})
        schema = load(ROOT / "app/schemas/audit_logs.py", {})
        session = load(ROOT / "app/core/db/session.py", {
            "app.core.db.engine": {"SessionLocal": db.SessionLocal},
            "app.core.registries": {"DATABASE_ERROR_CONNECTION_FAILED": "failed",
                                    "DATABASE_ERROR_HOST_BLOCKED": "blocked"},
        })
        service = load(ROOT / "app/services/audit_logs.py", {
            "app.core.db.session": {"get_session": session.get_session},
            "app.models.audit_logs": {"AuditLog": model.AuditLog},
            "app.schemas.audit_logs": {"AuditLogCreate": schema.AuditLogCreate},
        })
        audit = load(ROOT / "app/core/audit_logger.py", {
            "app.services.audit_logs": {"AuditLogService": service.AuditLogService},
            "app.schemas.audit_logs": {"AuditLogCreate": schema.AuditLogCreate},
        })
        active = peak = 0
        threads = set()
        physical = set()
        @event.listens_for(db.engine, "checkout")
        def checkout(conn, record, proxy):
            nonlocal active, peak
            active += 1
            peak = max(peak, active)
            threads.add(threading.get_ident())
            physical.add(conn.thread_id())
        @event.listens_for(db.engine, "checkin")
        def checkin(conn, record):
            nonlocal active
            active -= 1
        try:
            db.Base.metadata.create_all(db.engine)
            threads.clear()
            start = time.monotonic()
            with ThreadPoolExecutor(max_workers=16) as pool:
                list(pool.map(lambda i: audit.audit_logger.log(action=f"stress-{i}"), range(5000)))
            deadline = time.monotonic() + 180
            while audit._audit_queue.unfinished_tasks and time.monotonic() < deadline:
                time.sleep(.05)
            self.assertEqual(audit._audit_queue.unfinished_tasks, 0)
            self.assertEqual(db.engine.pool.checkedout(), 0)
            self.assertEqual(len(threads), 1)
            self.assertEqual(peak, 1)
            with db.SessionLocal() as s:
                total, unique = s.execute(select(func.count(), func.count(func.distinct(model.AuditLog.action)))).one()
                self.assertEqual((total, unique), (5000, 5000))
            self.assertEqual(db.engine.pool.checkedout(), 0)
            self.assertEqual(len(physical), 1)
            print(f"Real audit writes: {total}; unique: {unique}; peak checked out: {peak}; physical connections: {len(physical)}; elapsed: {time.monotonic()-start:.2f}s")
        finally:
            db.engine.dispose()

if __name__ == "__main__":
    unittest.main()

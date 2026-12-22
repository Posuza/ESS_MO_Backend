"""Direct MO service tests; no HTTP login or production DB settings."""
import os
import sys
import types
import unittest
import threading
import time
from contextlib import nullcontext
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime
from pathlib import Path
from unittest.mock import patch

if os.environ.get("GITHUB_ACTIONS") != "true" or os.environ.get("MO_ISOLATED_TEST") != "1":
    raise RuntimeError("Run only in the isolated GitHub Actions MySQL job")

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
config = types.ModuleType("app.core.config")
config.settings = types.SimpleNamespace(
    DB_ENGINE="mysql", DB_HOST="127.0.0.1", DB_PORT=3306,
    DB_USER="ci_user", DB_PASSWORD="ci_password", DB_NAME="ci_test")
sys.modules["app.core.config"] = config
# Avoid loading unrelated API schemas; individual schema modules are real.
schemas = types.ModuleType("app.schemas")
schemas.__path__ = [str(ROOT / "app/schemas")]
sys.modules["app.schemas"] = schemas

from fastapi import HTTPException
from sqlalchemy import Column, Integer, Table, select, func, delete, text
from app.core.db.engine import Base, engine, SessionLocal
from app.core.audit_logger import _audit_queue
from app.models.audit_logs import AuditLog
from app.models.employees import Employee
from app.models.fields import FieldModel
from app.models.departments import Department
from app.models.divisions import Division
from app.models.positions import Position
from app.models.rbac import RbacCapabilityGroup, RbacPositionMapping
from app.models.mo_daily_transactions import MoDailyTransaction
from app.models.mo_daily_transaction_details import MoDailyTransactionDetail1
from app.models.mo_daily_transaction_project import MoDailyTransactionProject
from app.models.mo_transaction_discipline_warning import MoTransactionDisciplineWarning
from app.models.mo_workflow_events import MoWorkflowEvent
from app.schemas.mo_daily_transactions import MoDailyTransactionCreate as Create, MoDailyTransactionUpdate as Update
from app.services import mo_daily_transactions as module
from app.core.mo import write_lock

S = module.MoDailyTransactionService
# Only reference-table keys unrelated to MO are fixtures; actors, RBAC and MO
# use the actual application ORM models, rules, and services.
for table, key in (("roles","role_id"),("name_prefixs","prefix_id"),
                   ("addresses","address_id"),("routes","route_id"),("shifts","shift_id")):
    Table(table, Base.metadata, Column(key, Integer, primary_key=True))

def call(fn, *args):
    with SessionLocal() as db:
        return fn(db, *args)

def actor(code):
    with SessionLocal() as db:
        e = db.get(Employee, code)
        db.expunge(e)
        return e

def drain():
    deadline = time.monotonic() + 20
    while _audit_queue.unfinished_tasks and time.monotonic() < deadline:
        time.sleep(.02)
    if _audit_queue.unfinished_tasks:
        raise AssertionError("Audit queue did not drain")
    if engine.pool.checkedout() != 0:
        raise AssertionError("Connection still checked out")

class InternalMOTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        assert engine.url.host == "127.0.0.1" and engine.url.database == "ci_test"
        Base.metadata.create_all(engine)
        with SessionLocal() as db:
            db.execute(Base.metadata.tables["roles"].insert().values(role_id=1))
            db.execute(Base.metadata.tables["name_prefixs"].insert().values(prefix_id=1))
            for code in ("990001","990002","990003","990004"):
                db.add(Employee(employee_code=code, password="000000", role_id=1,
                    name_prefix_id=1, first_name="Synthetic", last_name=code,
                    birth_date=date(1990,1,1), created_by=code, is_active=True))
                db.flush()
            db.add(FieldModel(field_id=1, field_name="CI field", created_by="990001"))
            db.flush()
            for i in (1,2):
                db.add(Department(department_id=i, department_name=f"CI dept {i}", field_id=1, created_by="990001"))
            db.add_all([Position(position_id=1, position_name="Director", created_by="990001"),
                        Position(position_id=2, position_name="Manager", created_by="990001")])
            db.flush()
            db.add(Division(division_id=1, division_name="CI division", field_id=1, department_id=1, created_by="990001"))
            db.flush()
            for code, dept, pos, div in (("990001",1,1,None),("990002",1,1,None),("990003",2,1,None),("990004",1,2,1)):
                e = db.get(Employee, code)
                e.field_id, e.department_id, e.position_id, e.division_id = 1, dept, pos, div
            for pos, group in ((1,"REGIONAL_DIRECTOR"),(2,"DISTRICT_MANAGER")):
                db.add(RbacCapabilityGroup(consumer_key="PRMS", group_key=group, group_name=group, semantic_version=1))
                db.add(RbacPositionMapping(consumer_key="PRMS", position_id=pos, revision=1, group_key=group,
                    semantic_version=1, state=1, effective_at=datetime(2020,1,1)))
            db.commit()
        cls.a, cls.b, cls.c, cls.manager = [actor(code) for code in ("990001","990002","990003","990004")]

    def setUp(self):
        drain()
        with SessionLocal() as db:
            for model in (MoWorkflowEvent, MoDailyTransactionDetail1, MoDailyTransactionProject,
                          MoTransactionDisciplineWarning, MoDailyTransaction, AuditLog):
                db.execute(delete(model))
            db.commit()

    def tearDown(self):
        drain()

    @classmethod
    def tearDownClass(cls):
        engine.dispose()

    def create(self, who=None, dept=1, div=0):
        return call(S.create_report, Create(department_id=dept, division_id=div,
            dept_guard_post_count=3, projects=[{"name":"CI project"}],
            disciplines=[{"key":"uniform","label":"Uniform","value":2}]), who or self.a)

    def update(self, rid, who=None, **changes):
        who = who or self.a
        if "version" not in changes:
            changes["version"] = self.get(rid, who)["version"]
        return call(S.update_report, rid, Update(**changes), who)

    def remove(self, rid, who=None, version=None):
        who = who or self.a
        return call(S.delete_report, rid, who, version if version is not None else self.get(rid, who)["version"])

    def get(self, rid, who=None):
        return call(S.get_report, rid, who or self.a)

    def expect(self, code, fn, *args, **kwargs):
        with self.assertRaises(HTTPException) as cm:
            fn(*args, **kwargs)
        self.assertEqual(cm.exception.status_code, code)

    def count(self, model):
        with SessionLocal() as db:
            return db.scalar(select(func.count()).select_from(model))

    def test_crud_details_and_access(self):
        r = self.create()
        rid = r["id"]
        self.assertEqual(self.get(rid)["dept_guard_post_count"], 3)
        self.assertEqual(self.get(rid)["projects"][0]["name"], "CI project")
        self.assertEqual(self.get(rid)["disciplines"][0]["value"], 2)
        self.expect(403, self.get, rid, self.c)
        self.expect(409, self.create, self.b)
        self.assertEqual(self.update(rid, self.b, dept_guard_post_count=9)["dept_guard_post_count"], 9)
        self.assertEqual(self.get(rid)["disciplines"][0]["value"], 2)
        self.remove(rid, self.a)
        self.expect(404, self.get, rid)
        for model in (MoDailyTransaction, MoDailyTransactionDetail1, MoDailyTransactionProject,
                      MoTransactionDisciplineWarning, MoWorkflowEvent):
            self.assertEqual(self.count(model), 0)
        drain()
        self.assertGreaterEqual(self.count(AuditLog), 3)

    def test_concurrent_duplicate_create(self):
        entered, release = threading.Event(), threading.Event()
        original = S._replace_detail1
        def hold(*args):
            entered.set()
            if not release.wait(10):
                raise TimeoutError("Test did not release writer")
            return original(*args)
        with patch.object(S, "_replace_detail1", side_effect=hold), ThreadPoolExecutor(max_workers=2) as pool:
            first = pool.submit(self.create)
            try:
                self.assertTrue(entered.wait(10))
                second = pool.submit(self.create, self.b)
                self.expect(409, second.result, 5)
            finally:
                release.set()
            first.result(10)
        self.assertEqual(self.count(MoDailyTransaction), 1)
        self.assertEqual(self.count(MoDailyTransactionDetail1), 1)

    def test_same_report_conflict_other_report_unblocked(self):
        rid = self.create()["id"]
        other = self.create(self.c, 2)["id"]
        entered, release = threading.Event(), threading.Event()
        original = S._build_response
        def hold(txn, db, *args):
            if txn.mo_daily_transaction_id == rid and not entered.is_set():
                entered.set()
                if not release.wait(15):
                    raise TimeoutError("Test did not release writer")
            return original(txn, db, *args)
        with patch.object(S, "_build_response", side_effect=hold), ThreadPoolExecutor(max_workers=4) as pool:
            first = pool.submit(self.update, rid, self.a, version=1, dept_guard_post_count=10)
            try:
                self.assertTrue(entered.wait(10))
                conflict = pool.submit(self.update, rid, self.b, version=1, dept_guard_post_count=20)
                self.expect(409, conflict.result, 5)
                conflict = pool.submit(self.remove, rid, self.b, 1)
                self.expect(409, conflict.result, 5)
                independent = pool.submit(self.update, other, self.c, version=1, dept_guard_post_count=30)
                self.assertEqual(independent.result(5)["dept_guard_post_count"], 30)
            finally:
                release.set()
            first.result(10)
        self.assertEqual(self.get(rid)["dept_guard_post_count"], 10)
        self.assertEqual(self.update(rid, self.b, dept_guard_post_count=11)["dept_guard_post_count"], 11)

    def test_workflow_edit_lock_approve_and_send_back(self):
        rid = self.create(self.manager, 1, 1)["id"]
        self.assertEqual(self.get(rid)["workflow_status"], "WAITING_DIRECTOR")
        self.expect(403, self.update, rid, self.manager, approved_status="APPROVED")
        self.assertEqual(self.update(rid, self.a, workflow_status="EDITING_DIRECTOR")["workflow_status"], "EDITING_DIRECTOR")
        self.expect(409, self.update, rid, self.b, dept_guard_post_count=8)
        self.expect(409, self.remove, rid, self.b)
        self.update(rid, self.a, workflow_status="WAITING_DIRECTOR")
        self.assertEqual(self.update(rid, self.b, approved_status="APPROVED")["approved_status"], "APPROVED")
        self.expect(409, self.update, rid, self.a, dept_guard_post_count=8)
        self.assertEqual(self.update(rid, self.b, approved_status="REJECTED")["workflow_status"], "RETURNED_TO_MANAGER")
        self.assertEqual(self.get(rid, self.manager)["approved_status"], "REJECTED")

    def test_transaction_rollback_and_recovery(self):
        with patch.object(module, "record_workflow_event", side_effect=RuntimeError("injected failure")):
            with self.assertRaisesRegex(RuntimeError,"injected failure"):
                self.create()
        self.assertEqual(self.count(MoDailyTransaction), 0)
        self.assertEqual(self.count(MoDailyTransactionDetail1), 0)
        r = self.create()
        rid = r["id"]
        with patch.object(module, "record_workflow_event", side_effect=RuntimeError("injected failure")):
            with self.assertRaisesRegex(RuntimeError,"injected failure"):
                self.update(rid, self.a, dept_guard_post_count=99)
        self.assertEqual(self.get(rid)["dept_guard_post_count"], 3)
        self.assertEqual(self.count(MoWorkflowEvent), 1)
        self.assertEqual(self.update(rid, self.b, dept_guard_post_count=7)["dept_guard_post_count"], 7)


    def test_stale_client_update_and_delete(self):
        r = self.create()
        rid, version = r["id"], r["version"]
        new = self.update(rid, self.b, version=version, dept_guard_post_count=15)
        self.assertEqual(new["version"], version + 1)
        self.expect(409, self.update, rid, self.a, version=version, dept_guard_post_count=99)
        self.expect(409, self.remove, rid, self.a, version)
        self.assertEqual(self.get(rid)["dept_guard_post_count"], 15)

    def test_independent_worker_duplicate_database_constraint(self):
        # Disable the local optimization to simulate separate worker processes.
        # Both requests pass the read check before either inserts.
        barrier = threading.Barrier(2)
        original = S._initial_workflow_status
        def both_checked(*args):
            result = original(*args)
            barrier.wait(10)
            return result
        def outcome(who):
            try:
                return self.create(who)["id"]
            except HTTPException as exc:
                return exc.status_code
        with patch.object(write_lock, "_request_lock", side_effect=lambda *a: nullcontext()), \
             patch.object(S, "_initial_workflow_status", side_effect=both_checked), \
             ThreadPoolExecutor(max_workers=2) as pool:
            outcomes = list(pool.map(outcome, (self.a, self.b)))
        self.assertEqual(outcomes.count(409), 1)
        self.assertEqual(self.count(MoDailyTransaction), 1)
        self.assertEqual(self.count(MoDailyTransactionDetail1), 1)

    def test_independent_worker_optimistic_update(self):
        r = self.create()
        rid, version = r["id"], r["version"]
        barrier = threading.Barrier(2)
        original = S._build_response
        seen = threading.local()
        def both_read(txn, db, *args):
            if txn.mo_daily_transaction_id == rid and not getattr(seen, "read", False):
                seen.read = True
                barrier.wait(10)
            return original(txn, db, *args)
        def outcome(who, count):
            try:
                return self.update(rid, who, version=version, dept_guard_post_count=count)
            except HTTPException as exc:
                return exc.status_code
        with patch.object(write_lock, "_request_lock", side_effect=lambda *a: nullcontext()), \
             patch.object(S, "_build_response", side_effect=both_read), \
             ThreadPoolExecutor(max_workers=2) as pool:
            a = pool.submit(outcome, self.a, 31)
            b = pool.submit(outcome, self.b, 32)
            results = [a.result(15), b.result(15)]
        self.assertEqual(results.count(409), 1)
        saved = next(x for x in results if isinstance(x, dict))
        self.assertEqual(saved["version"], version + 1)
        self.assertEqual(self.get(rid)["dept_guard_post_count"], saved["dept_guard_post_count"])
        self.assertEqual(self.count(MoWorkflowEvent), 2)

    def test_no_shared_org_record_lock(self):
        # Hold a MO create transaction open and independently acquire the shared
        # department row. This would time out with the old implementation.
        entered, release = threading.Event(), threading.Event()
        original = S._replace_detail1
        def hold(*args):
            entered.set()
            if not release.wait(15):
                raise TimeoutError("Test did not release writer")
            return original(*args)
        def lock_shared_department():
            with SessionLocal() as db:
                row = db.execute(select(Department).where(Department.department_id == 1).with_for_update(nowait=True)).scalar_one()
                return row.department_id
        with patch.object(S, "_replace_detail1", side_effect=hold), ThreadPoolExecutor(max_workers=2) as pool:
            first = pool.submit(self.create)
            try:
                self.assertTrue(entered.wait(10))
                self.assertEqual(pool.submit(lock_shared_department).result(5), 1)
            finally:
                release.set()
            first.result(10)


    def test_independent_worker_update_delete_race(self):
        report = self.create()
        rid, version = report["id"], report["version"]
        barrier = threading.Barrier(2)
        original = S._check_version
        def check(txn, expected):
            original(txn, expected)
            barrier.wait(10)
        def outcome(fn, *args, **kwargs):
            try:
                return fn(*args, **kwargs)
            except HTTPException as exc:
                return exc.status_code
        with patch.object(write_lock, "_request_lock", side_effect=lambda *a: nullcontext()), \
             patch.object(S, "_check_version", side_effect=check), \
             ThreadPoolExecutor(max_workers=2) as pool:
            a = pool.submit(outcome, self.update, rid, self.a, version=version, dept_guard_post_count=42)
            b = pool.submit(outcome, self.remove, rid, self.b, version)
            results = [a.result(15), b.result(15)]
        self.assertEqual(results.count(409), 1)
        if isinstance(results[0], dict):
            self.assertEqual(self.get(rid)["dept_guard_post_count"], 42)
            self.assertEqual(self.count(MoDailyTransactionDetail1), 1)
        else:
            self.expect(404, self.get, rid)
            self.assertEqual(self.count(MoDailyTransactionDetail1), 0)
            self.assertEqual(self.count(MoWorkflowEvent), 0)

if __name__ == "__main__":
    unittest.main()

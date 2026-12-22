"""Serialize MO writes that depend on the current report state.

Backend workers on the same machine use nonblocking file locks, so a competing
request gets a conflict immediately. MySQL additionally locks existing rows to
coordinate workers on different machines, with no schema change.
"""

from __future__ import annotations

import errno
import hashlib
import os
import tempfile
from contextlib import contextmanager
from functools import wraps
from inspect import signature
from pathlib import Path

from fastapi import HTTPException
from sqlalchemy import select

from app.models.departments import Department
from app.models.divisions import Division
from app.models.mo_daily_transactions import MoDailyTransaction

if os.name == "nt":
    import msvcrt
else:
    import fcntl


def _acquire_file_lock(lock_file):
    """Acquire a nonblocking exclusive lock on the same byte/file everywhere."""
    if os.name == "nt":
        lock_file.seek(0)
        try:
            # Windows permits byte-range locks beyond EOF; no file writes needed.
            msvcrt.locking(lock_file.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError as exc:
            if exc.errno in (errno.EACCES, errno.EAGAIN, errno.EDEADLK) or getattr(exc, "winerror", None) == 33:
                raise BlockingIOError(errno.EAGAIN, "Report lock is held") from exc
            raise
    else:
        fcntl.flock(lock_file, fcntl.LOCK_EX | fcntl.LOCK_NB)


def _release_file_lock(lock_file):
    if os.name == "nt":
        lock_file.seek(0)
        msvcrt.locking(lock_file.fileno(), msvcrt.LK_UNLCK, 1)
    else:
        fcntl.flock(lock_file, fcntl.LOCK_UN)


@contextmanager
def _request_lock(db, key: str):
    url = db.get_bind().url
    database = (
        os.path.realpath(url.database or "")
        if url.get_backend_name() == "sqlite"
        else f"{url.host}:{url.port}/{url.database}"
    )
    digest = hashlib.sha256(f"{database}:{key}".encode()).hexdigest()
    lock_dir = Path(tempfile.gettempdir()) / "ess_mo_write_locks"
    lock_dir.mkdir(exist_ok=True)
    with (lock_dir / digest).open("a+b") as lock_file:
        try:
            _acquire_file_lock(lock_file)
        except BlockingIOError:
            raise HTTPException(
                status_code=409,
                detail="Another request for this report is being processed",
            )
        try:
            yield
        finally:
            _release_file_lock(lock_file)


@contextmanager
def _write_lock(db, key: str, locked_row):
    with _request_lock(db, key):
        if db.get_bind().dialect.name == "sqlite":
            yield None
        else:
            # A locking read sees the latest committed row even under MySQL's
            # default repeatable-read isolation, and holds its lock until commit.
            row = db.execute(locked_row.with_for_update()).first()
            yield row


def serialize_report_create(func):
    """Allow only one creator per department/division through the check+save."""
    params = signature(func)

    @wraps(func)
    def wrapped(*args, **kwargs):
        bound = params.bind(*args, **kwargs)
        db = bound.arguments["db"]
        payload = bound.arguments["payload"]
        department_id = payload.department_id
        division_id = payload.division_id
        if division_id:
            locked_row = select(Division.division_id).where(
                Division.division_id == division_id,
                Division.department_id == department_id,
            )
        else:
            locked_row = select(Department.department_id).where(
                Department.department_id == department_id
            )
        try:
            with _write_lock(db, f"create:{department_id}:{division_id}", locked_row):
                return func(*args, **kwargs)
        except Exception:
            db.rollback()
            raise

    return wrapped


def serialize_report_change(func):
    """Recheck and write one report while other writers wait for that report."""
    params = signature(func)

    @wraps(func)
    def wrapped(*args, **kwargs):
        bound = params.bind(*args, **kwargs)
        db = bound.arguments["db"]
        report_id = bound.arguments["mo_daily_transaction_id"]
        locked_row = (
            select(MoDailyTransaction)
            .where(MoDailyTransaction.mo_daily_transaction_id == report_id)
            .execution_options(populate_existing=True)
        )
        try:
            with _write_lock(db, f"report:{report_id}", locked_row) as row:
                if db.get_bind().dialect.name != "sqlite" and row is None:
                    raise HTTPException(status_code=404, detail="Report not found")
                return func(*args, **kwargs)
        except Exception:
            db.rollback()
            raise

    return wrapped

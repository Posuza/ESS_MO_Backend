"""MO-only concurrency, without changing any existing database table.

Local Python locks reject conflicts immediately within one worker. MySQL named
locks coordinate workers and containers using the request's existing SQLAlchemy
connection. They do not lock organization rows or require schema changes.
"""
from contextlib import contextmanager
from functools import wraps
from hashlib import sha256
from inspect import signature
import logging
from threading import Lock

from fastapi import HTTPException
from sqlalchemy import event, text

_logger = logging.getLogger(__name__)
_guard = Lock()
_locks = {}


def _conflict():
    return HTTPException(status_code=409, detail="Another request for this report is being processed")


@contextmanager
def _request_lock(db, key: str):
    url = db.get_bind().url
    identity = (url.get_backend_name(), url.host, url.port, url.database, key)
    with _guard:
        lock = _locks.setdefault(identity, Lock())
        if not lock.acquire(blocking=False):
            raise _conflict()
    try:
        yield
    finally:
        with _guard:
            lock.release()
            del _locks[identity]


def _lock_name(db, key):
    # MySQL names are server-wide; namespace by database, not host alias.
    return "essmo:" + sha256(f"{db.get_bind().url.database}:{key}".encode()).hexdigest()[:58]


def _take_named_lock(db, conn, names, key):
    name = _lock_name(db, key)
    if name in names:
        return
    result = conn.execute(text("SELECT GET_LOCK(:name, 0)"), {"name": name}).scalar_one()
    if result == 0:
        raise _conflict()
    if result != 1:
        raise HTTPException(status_code=503, detail="Unable to acquire report coordination lock")
    names.append(name)


def _release_named_locks(conn, names):
    if not names:
        return
    try:
        if conn.invalidated or conn.closed:
            # An invalidated physical connection cannot own a server lock.
            if not conn.invalidated:
                raise RuntimeError("Connection closed before releasing MO lock")
            return
        for name in reversed(names):
            if conn.execute(text("SELECT RELEASE_LOCK(:name)"), {"name": name}).scalar_one() != 1:
                raise RuntimeError("MO named lock was not owned by this connection")
    except Exception:
        # Never place a connection that might hold a named lock back in the pool.
        if not conn.closed:
            conn.invalidate()
        _logger.exception("MO lock cleanup failed; connection discarded")
    finally:
        names.clear()


@contextmanager
def _database_lock(db, key: str):
    if db.get_bind().dialect.name != "mysql":
        yield
        return
    # Authentication/scope checks use the same session. End the preceding
    # read-only transaction so the write observes fresh committed data.
    if db.new or db.dirty or db.deleted:
        raise RuntimeError("MO write requires a clean request session")
    if db.in_transaction():
        db.rollback()
    conn = db.connection(execution_options={"isolation_level": "READ COMMITTED"})
    names = []
    def release(session):
        _release_named_locks(conn, names)
    event.listen(db, "after_commit", release)
    event.listen(db, "after_rollback", release)
    try:
        _take_named_lock(db, conn, names, key)
        db.info["_mo_named_lock"] = (conn, names)
        yield
    finally:
        _release_named_locks(conn, names)
        db.info.pop("_mo_named_lock", None)
        event.remove(db, "after_commit", release)
        event.remove(db, "after_rollback", release)


def lock_creation_scope(db, department_id, division_id):
    """When moving a report, reserve its destination scope until commit."""
    state = db.info.get("_mo_named_lock")
    if state is not None:
        conn, names = state
        _take_named_lock(db, conn, names, f"create:{department_id}:{division_id}")


def _serialize(func, get_key):
    params = signature(func)
    @wraps(func)
    def wrapped(*args, **kwargs):
        bound = params.bind(*args, **kwargs)
        db = bound.arguments["db"]
        key = get_key(bound.arguments)
        try:
            with _request_lock(db, key), _database_lock(db, key):
                try:
                    return func(*args, **kwargs)
                except Exception:
                    db.rollback()
                    raise
        except Exception:
            db.rollback()
            raise
    return wrapped


def serialize_report_create(func):
    return _serialize(func, lambda args: f"create:{args['payload'].department_id}:{args['payload'].division_id}")


def serialize_report_change(func):
    return _serialize(func, lambda args: f"report:{args['mo_daily_transaction_id']}")

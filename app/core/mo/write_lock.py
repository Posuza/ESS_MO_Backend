"""Local fast conflict rejection and database-enforced optimistic concurrency.

The in-process lock is an optimization, not the source of correctness:
the MO report unique constraint and SQLAlchemy version checks protect writes
across processes, operating systems and containers sharing the database.
No organization rows are explicitly locked.
"""
from contextlib import contextmanager
from functools import wraps
from inspect import signature
from threading import Lock

from fastapi import HTTPException
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm.exc import StaleDataError

_guard = Lock()
_locks = {}


@contextmanager
def _request_lock(db, key: str):
    url = db.get_bind().url
    identity = (url.get_backend_name(), url.host, url.port, url.database, key)
    with _guard:
        lock = _locks.setdefault(identity, Lock())
        if not lock.acquire(blocking=False):
            raise HTTPException(status_code=409, detail="Another request for this report is being processed")
    try:
        yield
    finally:
        with _guard:
            lock.release()
            del _locks[identity]


def _serialize(func, get_key):
    params = signature(func)

    @wraps(func)
    def wrapped(*args, **kwargs):
        bound = params.bind(*args, **kwargs)
        db = bound.arguments["db"]
        try:
            with _request_lock(db, get_key(bound.arguments)):
                return func(*args, **kwargs)
        except StaleDataError as exc:
            db.rollback()
            raise HTTPException(status_code=409, detail="Report changed; reload before retrying") from exc
        except IntegrityError as exc:
            db.rollback()
            message = str(exc.orig).lower()
            if "uq_mo_report_scope_day" in message or (
                "unique constraint failed" in message
                and "mo_daily_transactions.department_id" in message
                and "mo_daily_transactions.division_id" in message
                and "mo_daily_transactions.report_day" in message
            ):
                raise HTTPException(status_code=409, detail="A report already exists for this department, division and date") from exc
            raise
        except Exception:
            db.rollback()
            raise

    return wrapped


def serialize_report_create(func):
    return _serialize(func, lambda args: f"create:{args['payload'].department_id}:{args['payload'].division_id}")


def serialize_report_change(func):
    return _serialize(func, lambda args: f"report:{args['mo_daily_transaction_id']}")

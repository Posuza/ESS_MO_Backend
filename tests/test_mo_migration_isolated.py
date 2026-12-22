"""Verify the production migration against isolated legacy MySQL fixture tables."""
import os
import unittest
from pathlib import Path

from sqlalchemy import create_engine, text
from sqlalchemy.exc import IntegrityError

if os.environ.get("GITHUB_ACTIONS") != "true" or os.environ.get("MO_ISOLATED_TEST") != "1":
    raise RuntimeError("Only run on isolated CI MySQL")

engine = create_engine("mysql+pymysql://ci_user:ci_password@127.0.0.1:3306/ci_test")
script = (Path(__file__).resolve().parents[1] / "sql/mo_report_optimistic_concurrency_mysql.sql").read_text()
alter = script[script.index("ALTER TABLE mo_daily_transactions"):].strip().rstrip(";")
alter = alter.replace("mo_daily_transactions", "ci_migration_fixture")


class MigrationTest(unittest.TestCase):
    def setUp(self):
        with engine.begin() as db:
            db.execute(text("DROP TABLE IF EXISTS ci_migration_fixture"))
            db.execute(text("CREATE TABLE ci_migration_fixture (id INT AUTO_INCREMENT PRIMARY KEY, department_id INT NOT NULL, division_id INT NOT NULL, created_at DATETIME NOT NULL) ENGINE=InnoDB"))

    def tearDown(self):
        with engine.begin() as db:
            db.execute(text("DROP TABLE IF EXISTS ci_migration_fixture"))

    @classmethod
    def tearDownClass(cls):
        engine.dispose()

    def test_existing_reports_retained_and_unique_constraint(self):
        with engine.begin() as db:
            db.execute(text("INSERT INTO ci_migration_fixture (department_id, division_id, created_at) VALUES (1,0,'2026-12-01 10:00:00'), (1,0,'2026-12-02 10:00:00')"))
            db.execute(text(alter))
            rows = db.execute(text("SELECT id, version, report_day FROM ci_migration_fixture ORDER BY id")).all()
            self.assertEqual([(r.id, r.version, str(r.report_day)) for r in rows],
                             [(1,1,"2026-12-01"),(2,1,"2026-12-02")])
        with self.assertRaises(IntegrityError):
            with engine.begin() as db:
                db.execute(text("INSERT INTO ci_migration_fixture (department_id, division_id, created_at) VALUES (1,0,'2026-12-01 17:00:00')"))
        with engine.begin() as db:
            db.execute(text("INSERT INTO ci_migration_fixture (department_id, division_id, created_at) VALUES (1,1,'2026-12-01 17:00:00')"))
            self.assertEqual(db.scalar(text("SELECT COUNT(*) FROM ci_migration_fixture")), 3)

    def test_legacy_duplicates_abort_migration_without_data_loss(self):
        with engine.begin() as db:
            db.execute(text("INSERT INTO ci_migration_fixture (department_id, division_id, created_at) VALUES (1,0,'2026-12-01 10:00:00'), (1,0,'2026-12-01 17:00:00')"))
        with self.assertRaises(IntegrityError):
            with engine.begin() as db:
                db.execute(text(alter))
        with engine.begin() as db:
            self.assertEqual(db.scalar(text("SELECT COUNT(*) FROM ci_migration_fixture")), 2)
            columns = [row[0] for row in db.execute(text("SHOW COLUMNS FROM ci_migration_fixture"))]
            self.assertNotIn("version", columns)
            self.assertNotIn("report_day", columns)


if __name__ == "__main__":
    unittest.main()

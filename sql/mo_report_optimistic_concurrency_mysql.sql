-- MO-owned table only. Run in a planned deployment window after backup.
-- Check this query first: if rows appear, resolve duplicate reports manually.
SELECT department_id, division_id, DATE(created_at) AS report_day, COUNT(*) AS duplicates
FROM mo_daily_transactions
GROUP BY department_id, division_id, DATE(created_at)
HAVING COUNT(*) > 1;

-- MySQL 8: one atomic ALTER; duplicates cause the ALTER to fail, not data deletion.
-- Apply exactly once before deploying the matching backend/frontend.
ALTER TABLE mo_daily_transactions
    ADD COLUMN version INT NOT NULL DEFAULT 1,
    ADD COLUMN report_day DATE GENERATED ALWAYS AS (DATE(created_at)) STORED,
    ADD CONSTRAINT uq_mo_report_scope_day UNIQUE (department_id, division_id, report_day);

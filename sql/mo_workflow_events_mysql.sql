-- App-owned MO workflow history. Apply after ESS-Location RBAC is available.
-- No foreign key: the MO report service explicitly removes events on delete.
CREATE TABLE IF NOT EXISTS mo_workflow_events (
    event_id INT NOT NULL AUTO_INCREMENT,
    mo_daily_transaction_id INT NOT NULL,
    actor_employee_code VARCHAR(6) NOT NULL,
    actor_position_id INT NULL,
    actor_position_name VARCHAR(150) NULL,
    actor_group_key VARCHAR(64) NULL,
    actor_group_name VARCHAR(150) NULL,
    actor_status VARCHAR(32) NOT NULL,
    request_group_key VARCHAR(64) NULL,
    request_group_name VARCHAR(150) NULL,
    request_status VARCHAR(32) NULL,
    occurred_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (event_id),
    INDEX ix_mo_workflow_events_mo_daily_transaction_id_event_id
        (mo_daily_transaction_id, event_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

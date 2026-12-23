-- Strictly read-only review; no UPDATE, DELETE, INSERT or DDL.
-- Historical corrections require separate authorization and authentic evidence.
BEGIN TRANSACTION READ ONLY;
SELECT u.id AS execution_id, u.signal_id, u.status AS historical_execution_status,
       s.status AS historical_signal_status, u.executed_at AS declaration_time,
       u.broker_ticket, u.entry_price, u.volume,
       p.status AS historical_actual_status, p.realized_pnl, p.realized_r,
       CASE
         WHEN u.broker_ticket IS NULL AND u.entry_price IS NULL AND u.volume IS NULL
              AND COALESCE(u.metadata, '{}'::jsonb) = '{}'::jsonb
              AND o.id IS NULL
         THEN 'UNMATCHED'
         ELSE 'REVIEW_REQUIRED'
       END AS proposed_reconciliation_status
FROM user_executions u
JOIN signals s ON s.id = u.signal_id
LEFT JOIN performance_trades p ON p.execution_id = u.id AND p.source = 'ACTUAL'
LEFT JOIN trade_outcomes o ON o.execution_id = u.id
WHERE u.id IN ('0e22f622-4cbd-41c5-b197-ca82ed90fab9', '8b87abfb-baa8-4da8-b31b-33472f44215e')
ORDER BY u.executed_at;
ROLLBACK;


-- Task 9.2: evaluation runs create their own alerts and cases, flagged so the analyst queue never
-- shows them. Each eval alert has its own row (transaction_id 'eval-<run>-<variant>:<id>'), so the
-- live replay's alert for the same transaction and its case are never touched, and an injection
-- item's clean rerun gets a case of its own.
ALTER TABLE alerts ADD COLUMN is_eval boolean NOT NULL DEFAULT false;
ALTER TABLE cases  ADD COLUMN is_eval boolean NOT NULL DEFAULT false;
CREATE INDEX eval_items_pending ON eval_items (run_id) WHERE report_id IS NULL;

-- The report a case's current status rests on (P5 review). Written by the worker when a run it
-- still owns finishes, so a late report from a discarded run (double click, overlapping rerun)
-- never becomes what the analyst approves or what the STR is built from.
ALTER TABLE cases ADD COLUMN report_id bigint REFERENCES reports (id);

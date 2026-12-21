-- P13: the synthetic Indian dataset (fraudlens.india) runs next to IBM HI-Small in one database.
-- Every alert says which dataset it came from; existing rows are IBM's.
ALTER TABLE alerts ADD COLUMN dataset text NOT NULL DEFAULT 'ibm'
    CHECK (dataset IN ('ibm', 'india'));
CREATE INDEX alerts_dataset ON alerts (dataset);

-- The Indian dataset is rules only: its alerts carry this model version, which is never active,
-- so the IBM model stays the active one and score_minute's IBM path is unchanged.
INSERT INTO model_versions (id, metrics, params, active) VALUES
    ('fl-india-rules-v1', '{}'::jsonb,
     '{"kind":"rules-only","rules":["IN-R1","IN-R2","IN-M1"],"source":"fraudlens.india.rules"}'::jsonb,
     false)
ON CONFLICT (id) DO NOTHING;

-- Indian rules (fraudlens.india.rules). Thresholds come from the cited rules, not from fitting:
-- RBI KYC Directions 2025 (commercial banks) para 21(5)-(6) for Rs 50,000, PML Rules 2005
-- Rule 3(A) for Rs 10 lakh; IN-M1 follows the RBI mule-account directions of 27 Nov 2026.
-- They fire only on Indian data (IBM's scores files never contain these ids).
INSERT INTO rules (id, description, params, enabled) VALUES
    ('IN-R1', 'Structuring below Rs 50,000: 3+ branch cash deposits of Rs 45,000-49,999 in 7 days',
     '{"low":45000,"high":50000,"min_count":3,"days":7}'::jsonb, true),
    ('IN-R2', 'Cash just under the Rs 10 lakh report: 3+ cash deposits totalling Rs 9-10 lakh in 30 days',
     '{"min_deposit":100000,"low":900000,"high":1000000,"min_count":3,"days":30}'::jsonb, true),
    ('IN-M1', 'Mule pattern: 8+ senders in 48h and 80%+ of the money paid out again within 48h',
     '{"min_senders":8,"min_in":50000,"drain":0.8,"hours":48,"min_out":5000}'::jsonb, true)
ON CONFLICT (id) DO NOTHING;

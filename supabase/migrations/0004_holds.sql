-- P7: RBI mule-account debit-hold workflow (spec §5.9). fraudlens/workflow/holds.py moves a hold
-- through its states; every change bumps version, writes a hold_events row and an audit event.
-- Deadlines are absolute timestamps computed from the demo clock (system time plus
-- demo_clock.offset_seconds), so advancing the clock makes them fall due.

CREATE TABLE holds (
    id               bigserial PRIMARY KEY,
    case_id          bigint UNIQUE NOT NULL REFERENCES cases (id),
    account_key      text NOT NULL,
    state            text NOT NULL DEFAULT 'proposed' CHECK (state IN (
                         'proposed', 'senior_approved', 'hold_placed', 'awaiting_explanation',
                         'explanation_overdue', 'under_decision', 'referred_ncrp',
                         'release_due', 'released', 'archived')),
    version          int NOT NULL DEFAULT 0,
    proposed_by      uuid NOT NULL REFERENCES app_users (id),
    approved_by      uuid REFERENCES app_users (id),
    placed_at        timestamptz,
    notified_at      timestamptz,
    explanation_due  timestamptz,
    explanation_at   timestamptz,
    explanation      text,
    decision_due     timestamptz,
    decision         text CHECK (decision IN ('release', 'refer')),
    decision_reason  text,
    referred_at      timestamptz,
    release_due      timestamptz,
    released_at      timestamptz,
    retain_until     timestamptz,
    created_at       timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX holds_state ON holds (state);

CREATE TABLE hold_events (
    id      bigserial PRIMARY KEY,
    hold_id bigint NOT NULL REFERENCES holds (id),
    ts      timestamptz NOT NULL,           -- demo-clock time of the event
    actor   text NOT NULL,                  -- app_users.id, or 'system' for the deadline ticker
    event   text NOT NULL,
    payload jsonb NOT NULL DEFAULT '{}'::jsonb
);
CREATE INDEX hold_events_hold ON hold_events (hold_id, id);

ALTER TABLE holds       ENABLE ROW LEVEL SECURITY;
ALTER TABLE hold_events ENABLE ROW LEVEL SECURITY;

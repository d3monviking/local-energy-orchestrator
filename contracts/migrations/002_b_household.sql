-- 002_b_household: what households do from the app (contracts/api_household.md, C-3).

-- A household's own answer to an SMS/app DR offer. `replied` (existing)
-- stays the settlement flag "took part"; `response` records what the
-- household said and when, so a decline is visible too.
ALTER TABLE dr_offer
  ADD COLUMN IF NOT EXISTS response TEXT CHECK (response IN ('accepted', 'declined')),
  ADD COLUMN IF NOT EXISTS responded_at TIMESTAMPTZ;

-- One-tap override of an automated event (AC cycling, pump shift).
-- Settlement pays nothing for an overridden event; there is no penalty.
CREATE TABLE IF NOT EXISTS dr_override (
  run_id         TEXT NOT NULL REFERENCES run(run_id) ON DELETE CASCADE,
  household_id   TEXT NOT NULL REFERENCES household(id) ON DELETE CASCADE,
  event_id       TEXT NOT NULL,            -- 'AUTO-AC' | 'AUTO-PUMP' (the ledger's linked_event_id)
  overridden_at  TIMESTAMPTZ NOT NULL,     -- simulated time
  channel        TEXT NOT NULL CHECK (channel IN ('app', 'sms')),
  PRIMARY KEY (run_id, household_id, event_id)
);

-- Requests to join a programme (a smart plug for the pump, an IR blaster
-- for the AC, SMS offers). Not tied to a recorded run.
CREATE TABLE IF NOT EXISTS enrolment (
  id            BIGSERIAL PRIMARY KEY,
  household_id  TEXT NOT NULL REFERENCES household(id) ON DELETE CASCADE,
  programme     TEXT NOT NULL CHECK (programme IN ('pump_smart_plug', 'ac_ir_blaster', 'sms_offers')),
  channel       TEXT NOT NULL CHECK (channel IN ('app', 'sms', 'field')),
  status        TEXT NOT NULL DEFAULT 'requested' CHECK (status IN ('requested', 'installed', 'cancelled')),
  requested_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
  updated_at    TIMESTAMPTZ NOT NULL DEFAULT now()
);
-- At most one open request per household and programme.
CREATE UNIQUE INDEX IF NOT EXISTS uq_enrolment_open
  ON enrolment (household_id, programme) WHERE status = 'requested';

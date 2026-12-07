-- 008_a_islanding: community islanding in outages and BESCOM's line-clear lockout (docs/results_r6.md R6.4).
--
-- island_start / island_end   the block runs the DT's LV network in an outage; every home not on the backup circuit
--                             gets an essential supply (its smart meter limited to 150 W). island_end carries the
--                             homes served, customer-hours and energy.
-- island_blocked              an outage while a line clearance is in force: LEO did not island.
-- line_clear_on / _off        BESCOM took / returned a line clearance on this LV network.
-- line_clear                  the clearance itself: posted by BESCOM (or entered by the operator), pulled by the
--                             gateway, which confirms (acked_at) that islanding is blocked; and again when it is
--                             returned (release_acked_at), from then on islanding is allowed again.
ALTER TYPE event_kind_t ADD VALUE IF NOT EXISTS 'island_start';
ALTER TYPE event_kind_t ADD VALUE IF NOT EXISTS 'island_end';
ALTER TYPE event_kind_t ADD VALUE IF NOT EXISTS 'island_blocked';
ALTER TYPE event_kind_t ADD VALUE IF NOT EXISTS 'line_clear_on';
ALTER TYPE event_kind_t ADD VALUE IF NOT EXISTS 'line_clear_off';

CREATE TABLE IF NOT EXISTS line_clear (
  id               BIGSERIAL PRIMARY KEY,
  dt_id            TEXT NOT NULL,
  ref              TEXT NOT NULL DEFAULT '',        -- BESCOM's line-clear permit number
  requested_by     TEXT,
  reason           TEXT NOT NULL DEFAULT '',
  requested_at     TIMESTAMPTZ NOT NULL,
  released_at      TIMESTAMPTZ,
  gateway_id       TEXT,
  acked_at         TIMESTAMPTZ,
  release_acked_at TIMESTAMPTZ,
  created_at       TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS line_clear_dt ON line_clear (dt_id, id);

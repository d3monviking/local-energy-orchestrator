-- 006_a_busbar_power_audit: the busbar CT reading reaches the cloud; the DT energy audit and phase-imbalance check use it.
--
-- Apply before deploying a gateway that sends active_power_kw (gateway/store.py), or its sensor_reading rows are refused.
--
-- sensor_reading.active_power_kw: the busbar sensor's CT, phase feeder power at the end of the interval (kW, the battery
--   block excluded). Far-end sensors have no CT: NULL.
-- billed_energy: what the DISCOM billed each consumer on this DT for a period (its billing system, joined to LEO's
--   consumer-to-DT index). LEO does not create these numbers; the DISCOM supplies them.
-- energy_audit: the monthly comparison, one row per DT, period and phase ('ALL' = the whole DT).

ALTER TABLE sensor_reading ADD COLUMN IF NOT EXISTS active_power_kw DOUBLE PRECISION;

CREATE TABLE IF NOT EXISTS billed_energy (
  household_id TEXT NOT NULL REFERENCES household(id),
  period_start DATE NOT NULL,
  period_end   DATE NOT NULL,             -- exclusive
  import_kwh   DOUBLE PRECISION NOT NULL,
  export_kwh   DOUBLE PRECISION NOT NULL DEFAULT 0,
  source       TEXT NOT NULL,             -- e.g. 'bescom_billing'
  received_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
  PRIMARY KEY (household_id, period_start)
);

CREATE TABLE IF NOT EXISTS energy_audit (
  dt_id            TEXT NOT NULL,
  period_start     DATE NOT NULL,
  period_end       DATE NOT NULL,         -- exclusive
  phase            TEXT NOT NULL CHECK (phase IN ('R','Y','B','ALL')),   -- ALL: whole DT
  input_kwh        DOUBLE PRECISION NOT NULL,   -- busbar CT, scaled up for missing intervals
  billed_kwh       DOUBLE PRECISION NOT NULL,   -- billed import less billed export
  unaccounted_kwh  DOUBLE PRECISION NOT NULL,
  loss_pct         DOUBLE PRECISION NOT NULL,
  ct_coverage      DOUBLE PRECISION NOT NULL,   -- share of the period's intervals with a CT reading
  billed_coverage  DOUBLE PRECISION NOT NULL,   -- share of the DT's consumers with a bill for the period
  evidence         JSONB NOT NULL DEFAULT '{}',
  computed_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
  PRIMARY KEY (dt_id, period_start, period_end, phase)
);

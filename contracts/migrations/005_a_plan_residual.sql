-- 005_a_plan_residual: what is still wrong after the planned battery dispatch.
--
-- The day-ahead job (cloud/jobs/day_ahead.py) runs the feeder model a second time with the plan's battery setpoints
-- applied and keeps, per phase and interval, the lowest and highest bus voltage. When the operator approves the plan
-- the scheduler turns any sustained violation into a recommendation to the DISCOM, hours before it happens.
-- run.predicted_escalated_at marks that this has been done for a day (so it is done once).

CREATE TABLE IF NOT EXISTS plan_residual (
  run_id    TEXT NOT NULL REFERENCES run(run_id),
  ts_end    TIMESTAMPTZ NOT NULL,
  phase     phase_t NOT NULL,
  min_v     DOUBLE PRECISION NOT NULL,
  max_v     DOUBLE PRECISION NOT NULL,
  violation BOOLEAN NOT NULL,
  PRIMARY KEY (run_id, ts_end, phase)
);

ALTER TABLE run ADD COLUMN IF NOT EXISTS predicted_escalated_at TIMESTAMPTZ;

# DISCOM API and replay clock

Served by `cloud/routes/discom.py` (DISCOM) and the replay module (C-2). Owner: Grid & DISCOM stream.

**Status: C-2 and the DISCOM endpoints are built.** The replay clock (C-2) is the contract the Household stream depends on; the DISCOM endpoints are consumed only by the DISCOM dashboard.

---

## C-2 Replay clock

One shared "now" for replaying a recorded run, so the operator map, the DISCOM dashboard and the phone all show the same moment.

| Call | Effect |
|---|---|
| `GET /api/replay/state` | `{"run_id", "sim_time", "speed", "playing", "sim_start", "sim_end", "updated_at"}`. `speed` = simulated seconds per real second (360 = 1 h per 10 s). Before anything is loaded, `run_id` and `sim_time` are null. |
| `POST /api/replay/load` `{"run_id"}` | select a run; `sim_time` = run start, paused. Unknown run: 404. |
| `POST /api/replay/play` / `pause` | 409 if no run is loaded. Playing from the end starts over. |
| `POST /api/replay/seek` `{"sim_time"}` | jump. Needs a timezone, within the run (422 otherwise). |
| `POST /api/replay/speed` `{"speed"}` | `0 < speed <= 3600`; keeps the current moment. |

The clock stops at the end of the run (`playing` becomes false). State is in the API process's memory (one clock for everyone); a restart returns it to "no run loaded". It is **separate from the gateway's tick clock** (`sim/clock.py`), which only steps the simulation while a run is being recorded: do not follow `/now` for replay.

Clients poll `state` every 1–2 s and compute the current time locally between polls (`sim_time + speed × elapsed` while playing). They then pass that time as `at` to every read. Until this exists, clients pass `at` explicitly.

---

## DISCOM endpoints (task A3, built)

Served by `cloud/routes/discom.py`. Consumed by the DISCOM dashboard; read-only except `advance`. `at` is ISO 8601 **with a timezone** (422 otherwise); an unknown run is 404.

| Endpoint | Returns |
|---|---|
| `GET /api/discom/{run_id}/transformer?at=&baseline_run=&ambient_c=` | `{run_id, baseline_run, transformer_kva, ambient_c, as_of, run{peak_loading_pct, hours_above_rating, hot_spot_max_c, ageing_equivalent_hours}, baseline{same}, avoided{hours_above_rating, peak_loading_pct, ageing_equivalent_hours}, intervals[{ts_end, loading_pct, by_phase{R,Y,B}, baseline_loading_pct}]}`. `baseline_run` defaults to the no-LEO twin (same `sim_start`); `ambient_c` to the forecast's mean temperature, else 30. Loading is the worst phase; hours above rating use it; hot-spot and ageing use the three-phase mean (IEEE C57.91 cl. 7, `eval/thermal.py`, the same model as the sweep). Only intervals up to `at` are returned. |
| `GET /api/discom/{run_id}/tomorrow` | `{run_id, transformer_kva, worst_severity, events[]}`: the day-ahead forecast's predicted events with reasons (same rows as the operator console's predicted events). |
| `GET /api/discom/{run_id}/reliability` | `{run_id, n_outages, notices[], outages[{start, end, duration_min, cause, planned, scope, detected_by[], premises_on_backup, critical_premises_on_backup[{household_id, class, minutes_served}], critical_premise_minutes_served, restoration[{ts, batch, n_premises}]}]}`. Minutes served are backup-metered 15-minute intervals with energy delivered. |
| `GET /api/discom/{run_id}/flexibility?format=json\|csv` | **DFPO report.** `{run_id, baseline_method, events[{event_id, phase, window_start, window_end, target_kw, value_rs_per_kwh, n_offered, n_holdout, n_accepted, sms_verified_kwh, sms_verified_kw, holdout_comparison, transformer_peak{ts_end, baseline_kw, with_leo_kw, verified_reduction_kw}}], automated[], battery_discharged_kwh}`. `transformer_peak` is the busbar kW against the no-LEO twin at the baseline's peak interval inside the window. `holdout_comparison` is indicative only (a few homes, one window). CSV is one row per event. |
| `GET /api/recommendations/{run_id}` | action queue (existing) |
| `POST /api/recommendations/{run_id}/{rec_id}/advance` | open → acknowledged → dispatched → resolved (existing; A5 adds the webhook) |
| `GET /api/recommendations/{run_id}/export` | the queue as `contracts/schemas/recommendation.schema.json` objects, for the DISCOM's own systems (replaces the `.json` suffix idea) |
| `GET /api/impact` | year-sweep reliability and economics (existing) |

Tests: `tests/test_discom_api.py`.

## When the DISCOM is told, and how it is not lost (A5, live escalation)

A recommendation reaches the DISCOM at three moments (`cloud/escalation.py`, run by `cloud/scheduler.py`); every one is stored on
the dashboard first, and the push to the DISCOM's own system is the second channel:

| moment | `evidence.basis` | what |
|---|---|---|
| plan approved (about 23:30 IST the evening before) | `predicted` | the day-ahead model run again with the planned battery dispatch applied: any voltage still out of limits for an hour or more, raised hours ahead. DR is not counted. `plan_residual` holds the rows |
| an unplanned grid loss is recorded by the gateway | `event` | the scope-and-crew card, raised at once (`evidence.ongoing: true`), updated once when power returns. A planned cut (load shedding) is the DISCOM's own and is not escalated |
| the far-end sensors read voltage out of limits for an hour | `measured` | if a `predicted` card already covers it, that card is updated (`evidence.confirmed_by_measurement`) instead of a second one |

Recommendations now also carry `raised_at` (when LEO raised it, in the clock the system runs on) and `updated_at`, and
`push` (`{status: pending|delivered|failed, attempts, last_error, delivered_at}`, `null` if no push is configured). `/export` keeps the
schema's shape unchanged.

### Push to the DISCOM's system

Set `LEO_WEBHOOK_URL` (and optionally `LEO_WEBHOOK_SECRET`). Unset, nothing is queued. `POST <url>`, `Content-Type: application/json`:

```json
{"event": "recommendation.created" | "recommendation.updated" | "recommendation.status_changed",
 "run_id": "live-2026-04-27", "recommendation": { ...same fields as GET /api/recommendations/{run}/export... },
 "delivery_id": 41, "attempt": 3, "sent_at": "2026-04-26T18:00:00+00:00"}
```

* **Durable:** the message is a row in `webhook_delivery`, written in the same transaction as the recommendation (or the status
  change). A crash or restart cannot lose it, and nothing is announced that was not stored.
* **Retried:** a failure backs off 30 s, 1 min, 2 min ... capped at 1 h, for `LEO_WEBHOOK_GIVE_UP_H` hours (default 72). After that
  the row is `failed` (kept, visible on the card), not deleted. Delivery is run by the scheduler every second.
* **In order:** one message per recommendation is in flight at a time; a later change waits for an earlier one still retrying.
* **At least once:** a repeat is possible (an answer lost after a successful send). Every message has a stable `Idempotency-Key`
  header (and `delivery_id`, which only grows); drop a key you have seen, and ignore a `delivery_id` older than the newest you hold.
* **Signed** with `LEO_WEBHOOK_SECRET`: `X-LEO-Signature: sha256=<hex HMAC-SHA256 of the raw body>`.
* **Changes of window while a problem continues are not pushed**; a change of severity, an outage ending or a prediction being
  confirmed is.

---

## Operator console addition: day-ahead prices

Served by `cloud/routes/operator.py`. Added by the Household stream for the Plan page's price curve.

| Endpoint | Returns |
|---|---|
| `GET /api/prices/{date}` | `{date, source, unit: "Rs/kWh", hours[{hour_ist, rs_per_kwh}]}`: 24 IEX day-ahead prices for an ISO date, from `eval/data/iex_dam_hourly.csv` (`eval/iex_prices.load()`). 404 when the date is missing. |

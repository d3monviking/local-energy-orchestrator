# The models in LEO: what runs, when, and how new data reaches them

Three components learn from data. Everything else that makes a decision is a rule, an optimisation or physics, listed at the end so
the line between "learned" and "engineered" is clear.

| model | what it predicts | where it runs | how often | learns from new data how |
|---|---|---|---|---|
| **Load forecaster** (LightGBM quantile regression, P10/P50/P90) | each phase's *gross* household load, every 15 minutes, 36 h ahead | the cloud's day-ahead job, 19:30 IST | once a day (inference); weights change only at a retrain | its inputs move every day; its weights change only when retrained (see "Not wired yet") |
| **PV forecaster** (physics chain + one fitted scale factor) | rooftop solar per kWp, scaled per household | same job | once a day | the scale factor `k` is refitted (designed: monthly) |
| **DR bandit** (LinUCB, one ridge model per incentive level) | kWh a household will cut for a given offer | the DR engine, when an event is called | per event | updated with each event's verified kWh |

## 1. Load forecaster (`gateway/forecast/load_model.py`)

* **Model.** Three LightGBM regressors (200 trees, 31 leaves, learning rate 0.05) trained with the quantile loss at 0.1, 0.5 and
  0.9. One model is shared by all phases and neighbourhoods; static features tell them apart, because one phase alone has too little
  data.
* **Features (18).** Interval of day, day of week, month, holiday and festival flags; temperature, humidity, heat index, mean
  temperature of the last 24 h, rain flag; the load in the same slot yesterday and last week, the 7-day mean and the recent daily
  peak; household count, total sanctioned load, AC/cooler share, commercial share.
* **The data-latency rule is enforced in code.** Features are built only from readings whose `received_at` is no later than the run
  time, and it raises if handed anything newer. Meter data reaches LEO a day late (the DISCOM's meter-data exchange), so for a
  target 24–36 h out the freshest lag is two days old.
* **Target.** Gross load. Net load for the plan is gross minus the PV forecast, because a net meter mixes consumption and generation.
* **How its output is used.** The P50 drives the battery plan (`planner_shave`) and the safe limits; the P50 plus a bias corrected from
  recent measured error is what the gateway's live decisions use; the P90 is kept for the stress view. The gateway itself runs no model:
  it reads the stored forecast.
* **Evaluation.** The year sweep trains in four folds with the evaluated weeks (plus or minus a day) held out, so no forecast is scored
  on data it was fitted to. Against the simulated truth the mean absolute error is about 7.6% of load and the evening peak is timed
  within 15 minutes on 97% of days, which is better than a real forecast would be, because truth and model come from the same
  generator (see `docs/battery_plan_vs_live.md`).

## 2. PV forecaster (`gateway/forecast/pv_model.py`)

A calibrated physics model, not a neural net: solar position, plane-of-array irradiance (Perez), cell temperature (Faiman), DC and AC
output (PVWatts), wiring loss, per kWp. One assumed tilt and azimuth for every roof, because that is all a real deployment would know;
a single per-neighbourhood factor `k` absorbs the difference. `k` is fitted in four passes (the fit is circular: the load model needs
PV to rebuild gross load, and PV needs the load model to separate consumption from generation), then re-fitted with pass 3 alone.

## 3. DR bandit (`cloud/dr_engine/linucb.py`, `selection.py`)

* **What it decides.** For each eligible household and each event, which offer (Rs 0, 25, 50 or 100 per event) maximises expected
  profit, given a predicted kWh reduction. It predicts kWh, not profit, so that a change in the value of a kWh does not throw away what
  it learned about how households respond.
* **Model.** LinUCB: a ridge regression per offer level, with an exploration bonus. About 15 features per arm: the household's usual
  load in the window, whether it has an AC or pump, whether it is a business and open at the time, its past response rate to free
  appeals and to paid offers, average verified reduction, days since the last offer, offers this month, the event's start hour and
  temperature.
* **Training.** Pre-trained offline on 30 simulated days of offers at realistic times (exploration weight 0.6), then served with the
  exploration weight lowered to 0.15. This is a stand-in for a bandit that already has history.
* **Update.** The design updates it daily from the verified kWh that settlement computes the morning after an event.
  Holdout households (10%, never offered) give an independent check of the reduction the model claims.
* **Guard rails that are not learned.** At most 4 offers a household a month, at least 3 days between offers, consent required,
  payment floored at zero.

## What is not a learned model

| component | what it is |
|---|---|
| battery plan (`planner_shave`) | an optimisation (water-filling over the load curve), no training |
| live control (`controller.py`, hybrid policy) | rules and the same optimisation re-run; deviations from the plan are bounded and logged |
| network model (`network_model.py`) | three-phase power flow (pandapower): safe charge and discharge limits, predicted voltages |
| transformer ageing (`eval/thermal.py`) | IEEE C57.91 clause 7 thermal model |
| outage detection, backup allocation, restoration | rules |
| recommendations | thresholds on measured or predicted voltage and on outage events |
| household behaviour in the simulator (`sim/personas.py`, numbers in `personas.yaml`) | the *world's* assumptions about how people respond, in a file labelled as assumptions (the persona mix and each persona's response curve); LEO never sees them |

## When each thing runs, live

```
every 15 min  gateway    reads sensors and batteries, re-checks the plan against the measured load (rules, no model)
19:30 IST     cloud      day-ahead job: load forecast + PV forecast -> feeder model -> battery plan (draft)
23:30 IST     operator   approves the plan; the scheduler then escalates what it leaves out of limits to the DISCOM
event day     cloud      DR bandit picks offers (about 21:45 IST the evening before an event)
morning       cloud      settlement verifies each household's reduction against its baseline -> update the bandit
```

## Not wired yet (designed, partly built)

These are the honest gaps between the design and what runs today:

1. **Weekly load retrain is written but not scheduled.** `cloud/training.py` has `weekly_retrain` (versioned artifacts) and a monthly
   PV refit, and the loader exists, but nothing calls them and the day-ahead job does not load artifacts. In the live-mode runs the job
   trains once, when its data provider is loaded, from the simulated world's whole history, which includes days after the one being
   planned. That is fine for exercising the live code path and wrong for measuring accuracy; the sweep's held-out folds are where
   accuracy is measured. Wiring it: run `weekly_retrain` from the scheduler on the day-late meter data, version the artifact, and have the
   day-ahead job load the latest one.
2. **Training does not yet exclude outages, the hour after restoration, or DR event windows**, which would teach the model to
   under-predict exactly the peaks it exists to plan for. The module's own header says so. The logs needed to build the mask now exist
   (events, DR windows).
3. **The DR bandit's state is not saved, and the live scheduler does not run DR.** It is trained and updated inside the recording script
   and the sweep; `theta` and `A` are never stored, and nothing calls event selection or next-morning settlement on a clock. Wiring it:
   persist the bandit, schedule the 21:45 IST offers and the 09:00 IST settlement, and apply each event's verified kWh as an update.
4. **No forecast-accuracy monitoring.** Nothing compares forecast with measured load as days pass or raises an alarm when the error
   drifts. The gateway keeps a rolling bias correction, but it is not reported.
5. **Real inputs.** Meter history and weather come from the simulated world (`sim/world_inputs.py`); a deployment supplies the day-late
   meter feed and a weather forecast service behind the same interface.

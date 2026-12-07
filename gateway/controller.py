"""gateway/controller.py — LEO's live decision core: C7 (live battery
correction, Normal / Pre-outage) and C9 (outage detection, Backup,
Restoration). Pure logic, no I/O.

Two callers run exactly this code:

  gateway/service.py  the edge gateway: feeds it what arrives over MQTT
                      (sensor uplinks, power-fail events) and Modbus
                      (battery and premise-meter telemetry), and writes
                      what it returns back to the devices and to Postgres.
  eval/sweep.py       the year-sampled evaluation: feeds `live_decision`
                      the same observations in-process, so the published
                      numbers come from the decisions the gateway makes.

What LEO is allowed to know here is only what its own devices report:
the busbar CT (phase feeder load, which excludes the block itself), the
busbar and far-end voltage sensors, sensor power-fail / restore events,
and the inverters' own state of charge. Never the simulated truth.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Optional

import numpy as np
import pandas as pd

from gateway.orchestrator.modes import ModeState, ModeTransition, transition
from gateway.orchestrator.planner_shave import CHARGE_WINDOW_IST, DISCHARGE_WINDOW_IST, in_window, live_setpoint
from gateway.outage import allocate_backup_power, classify_outage, stage_restoration

PHASES = ("R", "Y", "B")

# How the battery relates to the plan the operator approved (docs/…: "plan as the baseline"):
#   plan     follow the approved schedule exactly; only the safety rules (voltage limits, the pre-outage
#            reserve, the pack's own limits) may override it.
#   resolve  ignore the schedule's setpoints and re-run the same peak-shaving calculation every 15 minutes on
#            what is left of the window (the original behaviour, kept for comparison).
#   hybrid   follow the schedule; question it only when it is no longer sound, and then move each setpoint by
#            a bounded amount toward the re-solved one, saying why (rule_triggered).
# The inverters report, over their wired Modbus link, whether grid voltage is at their terminals. That is a second,
# independent way to know the grid has gone, for when the radio sensors cannot say (their gateway has lost power, a storm
# has dropped their messages). Alone it must be seen this many times in a row before it is believed; with a sensor on the
# same phase already reporting loss it is believed at once.
INVERTER_CONFIRM = 2

POLICIES = ("plan", "resolve", "hybrid")
DEFAULT_POLICY = "hybrid"           # chosen from eval/policy_compare.py: docs/battery_plan_vs_live.md


@dataclass(frozen=True)
class PolicyParams:
    band_pct: float = 0.20      # the measured load may differ from the forecast by this share ...
    band_kw: float = 4.0        # ... or this many kW, whichever is larger, before the plan is questioned
    energy_tol: float = 0.20    # usable energy may differ from what the rest of the plan needs by this share
    max_dev_frac: float = 0.5   # a deviation moves a setpoint at most this share of the block's power off the plan
    min_dev_kw: float = 0.25    # a move smaller than this is not a deviation (it is the plan, to rounding)
DT_H = 0.25
INTERVAL = timedelta(minutes=15)

SOC_BACKUP_FLOOR = 0.05      # in Backup the BMS lets the block dig below the daily 15% floor
# Community islanding (docs/results_r6.md R6.4): with the grid down on a phase, the block runs the DT's LV network
# (motorised changeover at the DT onto the inverters' load port) and every home that is not a registered backup
# premise gets an essential supply, its smart meter limited to this (lights, fans, phone charging).
ISLAND_KW_HOME = 0.15
PRE_OUTAGE_SOC_CAP = 0.90    # Pre-outage never asks for more than a full block
PRE_OUTAGE_MARGIN = 1.5      # reserve = 1.5 x the backup premises' allowance for the announced cut
# (verify) How long C9 plans an unannounced outage to last when spreading
# the remaining charge over it. ESMI-style medians are ~35 min with a long
# tail; planning for 2 h keeps the clinic powered through most of the tail.
# If the outage outlasts the estimate, the estimate is pushed out.
UNPLANNED_EXPECTED = timedelta(hours=2)
UNPLANNED_EXTENSION = timedelta(minutes=30)
RESTORATION_BATCH_GAP = timedelta(minutes=3)

CAUSE_BY_CLASS = {"upstream": "upstream_fault", "phase_fault": "phase_fault", "local": "local_fault"}


@dataclass(frozen=True)
class BlockSpec:
    phase: str
    capacity_kwh: float
    power_kw: float
    soc_min: float = 0.15
    soc_max: float = 0.90
    efficiency: float = 0.92


@dataclass
class Decision:
    setpoint_kw: float          # + discharge, - charge
    rule: Optional[str]         # why, for dispatch.rule_triggered and the console
    mode: str                   # dispatch.mode for this block
    max_charge_kw: float = 0.0  # safe limits the setpoint was clipped to
    max_discharge_kw: float = 0.0


@dataclass
class EventRecord:
    ts: datetime
    kind: str                   # event_kind_t
    scope: str
    payload: dict
    source: str = "gateway"


def pre_outage_reserve_soc(block: BlockSpec, backup_kw_on_phase: float, cut_hours: float) -> float:
    """§9.3 Pre-outage floor: what this phase's backup premises can draw
    through the announced cut, plus a 50% margin, above the backup floor."""
    need_kwh = PRE_OUTAGE_MARGIN * backup_kw_on_phase * cut_hours
    return min(PRE_OUTAGE_SOC_CAP, SOC_BACKUP_FLOOR + need_kwh / (block.capacity_kwh * block.efficiency))


def _bms_clip(sp: float, soc: float, block: "BlockSpec") -> float:
    """What the pack can actually deliver or absorb this interval."""
    if sp > 0:
        return min(sp, max(0.0, soc - block.soc_min) * block.capacity_kwh * block.efficiency / DT_H)
    if sp < 0:
        return -min(-sp, max(0.0, block.soc_max - soc) * block.capacity_kwh / block.efficiency / DT_H)
    return sp


def _follow_plan(i: int, *, plan_kw: np.ndarray, resolved_sp: float, measured: float, forecast_p50_kw: np.ndarray,
                 soc: float, block: "BlockSpec", local_hour: np.ndarray, max_ch: float, max_dis: float,
                 policy: str, params: PolicyParams) -> tuple[float, Optional[str]]:
    """The setpoint under the 'plan' and 'hybrid' policies, and the reason if it left the plan."""
    plan_sp = _bms_clip(float(np.clip(plan_kw[i], -max_ch, max_dis)), soc, block)
    if policy == "plan":
        return plan_sp, None
    fc = float(forecast_p50_kw[i])
    load_off = abs(measured - fc) > max(params.band_pct * abs(fc), params.band_kw)
    energy_off = False
    if in_window(local_hour[i], DISCHARGE_WINDOW_IST):
        mask = in_window(local_hour[i:], DISCHARGE_WINDOW_IST)
        need = float(np.clip(plan_kw[i:][mask], 0, None).sum()) * DT_H          # what the rest of the plan delivers
        have = max(0.0, soc - block.soc_min) * block.capacity_kwh * block.efficiency
        energy_off = need > 0 and abs(have - need) > params.energy_tol * need
    elif in_window(local_hour[i], CHARGE_WINDOW_IST):
        mask = in_window(local_hour[i:], CHARGE_WINDOW_IST)
        need = float(-np.clip(plan_kw[i:][mask], None, 0).sum()) * DT_H         # what the rest of the plan draws
        room = max(0.0, block.soc_max - soc) * block.capacity_kwh / block.efficiency
        energy_off = need > 0 and abs(room - need) > params.energy_tol * need
    if not (load_off or energy_off):
        return plan_sp, None
    lim = params.max_dev_frac * block.power_kw
    sp = float(np.clip(resolved_sp, plan_sp - lim, plan_sp + lim))
    if abs(sp - plan_sp) < params.min_dev_kw:       # questioning the plan changed nothing worth reporting
        return plan_sp, None
    return sp, ("forecast_miss" if load_off else "energy_adjust")


def live_decision(
    i: int,
    *,
    load_kw: Optional[float],
    busbar_v_pu: float,
    far_end_v_pu: float,
    soc: float,
    block: BlockSpec,
    dvdp_pu_per_kw: float,
    v_limit_pu: float,
    forecast_p50_kw: np.ndarray,
    bias_kw: float,
    local_hour: np.ndarray,
    pre_outage: bool,
    reserve_soc: float,
    plan_kw: Optional[np.ndarray] = None,
    policy: str = "resolve",
    params: PolicyParams = PolicyParams(),
    price_shift_kw: Optional[np.ndarray] = None,
    limit_kw: Optional[float] = None,
    charge_limit_kw: Optional[float] = None,
) -> tuple[Decision, float]:
    """One block's setpoint for interval i, and the updated forecast bias.

    1. Safe limits from the busbar voltage and its sensitivity to battery
       power, so a battery action never creates a violation of its own.
    2. Pre-outage below the reserve: top up as fast as the limit allows.
    3. Otherwise re-solve the peak-shave / valley-fill plan on what is
       left of the window (planner_shave.live_setpoint), with the floor
       raised to the reserve in Pre-outage.
    4. A far-end overvoltage forces extra charging to absorb the export.

    5. charge_limit_kw (the phase's rating): charging never lifts the measured
       phase load above it, whatever rule asked for the charge (plan, reserve
       top-up); absorbing a far-end export is exempt (the phase is exporting).

    `load_kw` is the busbar CT reading; None (a dropped uplink) falls back
    to the bias-corrected forecast and leaves the bias unchanged.
    """
    max_dis = float(np.clip((1 + v_limit_pu - busbar_v_pu) / dvdp_pu_per_kw, 0, block.power_kw))
    max_ch = float(np.clip((busbar_v_pu - (1 - v_limit_pu)) / dvdp_pu_per_kw, 0, block.power_kw))
    measured = load_kw if load_kw is not None else float(forecast_p50_kw[i]) + bias_kw
    if pre_outage and soc < reserve_soc:
        sp, rule = -max_ch, "pre_outage_reserve"
    else:
        floor = max(block.soc_min, reserve_soc) if pre_outage else block.soc_min
        sp, rule = live_setpoint(i, measured, forecast_p50_kw, bias_kw, local_hour, soc, block.capacity_kwh,
                                 block.power_kw, floor, block.soc_max, block.efficiency, price_shift_kw, limit_kw)
        if policy != "resolve" and plan_kw is not None and not pre_outage:
            sp, rule = _follow_plan(i, plan_kw=plan_kw, resolved_sp=sp, measured=measured, forecast_p50_kw=forecast_p50_kw,
                                    soc=soc, block=block, local_hour=local_hour, max_ch=max_ch, max_dis=max_dis,
                                    policy=policy, params=params)
        if far_end_v_pu > 1 + v_limit_pu and soc < block.soc_max:
            sp, rule = min(sp, -max_ch), "overvoltage"
    if charge_limit_kw is not None and sp < 0 and rule != "overvoltage":
        sp = max(sp, -max(0.0, charge_limit_kw - measured))
    sp = float(np.clip(sp, -max_ch, max_dis))
    new_bias = measured - float(forecast_p50_kw[i]) if load_kw is not None else bias_kw
    mode = "pre_outage" if pre_outage else "normal"
    return Decision(sp, rule, mode, max_ch, max_dis), new_bias


def local_hours(day_ts: pd.DatetimeIndex) -> np.ndarray:
    """IST hour of each interval END, the convention planner_shave uses."""
    return ((day_ts.hour + day_ts.minute / 60.0 + 5.5) % 24).to_numpy()


def day_intervals(plan_date) -> pd.DatetimeIndex:
    """The 96 interval ends of a UTC simulation day."""
    return pd.date_range(pd.Timestamp(plan_date, tz="UTC") + pd.Timedelta(minutes=15), periods=96, freq="15min")


@dataclass
class _Notice:
    notice_ts: datetime
    start: datetime
    end: datetime
    reason: str
    reserve_soc: dict


@dataclass
class _Outage:
    start: datetime
    scope: str
    cause: str
    planned: bool
    phases: list
    expected_end: datetime
    island: bool = False                 # the LV network is islanded (homes on essential supply)
    island_homes: int = 0
    island_customer_h: float = 0.0       # sum over homes of hours on essential supply
    island_kwh: float = 0.0
    last_ts: Optional[datetime] = None


@dataclass
class TickOutput:
    events: list = field(default_factory=list)          # [EventRecord]
    transitions: list = field(default_factory=list)     # [ModeTransition]
    premise_limits_a: Optional[dict] = None             # {household_id: amps}; None = unchanged
    island_limit_w: Optional[dict] = None               # {phase: W per home on essential supply, 0 = off}; None = unchanged


class Controller:
    """Stateful C7 + C9 for one distribution transformer.

    `sensors`: id, phase, placement ('busbar' | 'far_end'), bus_id.
    `premises`: household_id, phase, priority_class, max_current_a.
    `dvdp`: per-phase busbar voltage sensitivity to battery power (pu/kW),
    from the gateway's own network model (C6).
    """

    def __init__(self, blocks: dict[str, BlockSpec], sensors: pd.DataFrame, premises: pd.DataFrame,
                 nominal_v_ln: float, v_limit_pct: float, dvdp: dict[str, float],
                 policy: str = DEFAULT_POLICY, params: PolicyParams = PolicyParams(),
                 homes: Optional[pd.DataFrame] = None, island_kw_home: float = 0.0):
        """`homes`: household_id, phase of every home on the DT (islanding serves those not in `premises`);
        `island_kw_home` 0 turns islanding off."""
        if policy not in POLICIES:
            raise ValueError(f"policy must be one of {POLICIES}, not {policy!r}")
        self.policy, self.params = policy, params
        self.plan_kw: dict[str, np.ndarray] = {}
        self.blocks = blocks
        self.sensors = sensors.reset_index(drop=True)
        self.premises = premises.reset_index(drop=True)
        self.nominal_v_ln = nominal_v_ln
        self.v_limit_pu = v_limit_pct / 100.0
        self.dvdp = {p: max(v, 1e-6) for p, v in dvdp.items()}
        self.mode = ModeState(mode="normal")
        self.supply = {sid: True for sid in self.sensors["id"]}     # what each sensor last reported about itself
        self.inv_grid = {p: True for p in PHASES}                   # what the inverters say, once believed
        self._inv_absent = {p: 0 for p in PHASES}
        self._sensors_of = {p: list(self.sensors.loc[self.sensors["phase"] == p, "id"]) for p in PHASES}
        self.notice: Optional[_Notice] = None
        self.outage: Optional[_Outage] = None
        self.bias = {p: 0.0 for p in PHASES}
        self.day_ts: Optional[pd.DatetimeIndex] = None
        self.local_hour: Optional[np.ndarray] = None
        self.forecast_p50: dict[str, np.ndarray] = {}
        self.island_kw_home = float(island_kw_home)
        self.line_clear = False          # BESCOM has a line clearance on this LV network: never island it
        reg = set(self.premises["household_id"])
        h = homes if homes is not None else pd.DataFrame(columns=["household_id", "phase"])
        self.island_n = {p: int(((h["phase"] == p) & ~h["household_id"].isin(reg)).sum()) for p in PHASES}

    # ---- community islanding ----------------------------------------------

    def _island_on(self) -> bool:
        return getattr(self, "island_kw_home", 0.0) > 0 and not getattr(self, "line_clear", False)

    def set_line_clear(self, ts: datetime, on: bool, ref: str = "", by: str = "") -> TickOutput:
        """BESCOM takes (or returns) a line clearance on this LV network: while it is on, LEO never islands it, so no
        lineman can find it live from the battery side. Critical premises keep their own backup circuit."""
        out = TickOutput()
        if getattr(self, "line_clear", False) == on:
            return out
        self.line_clear = on
        out.events.append(EventRecord(ts, "line_clear_on" if on else "line_clear_off", "lv_network",
                                      {"ref": ref, "by": by}, source="discom"))
        if on and self.outage is not None and self.outage.island:
            self._end_island(ts, out, reason="line clearance")
        return out

    def _island_kw(self, p: str) -> float:
        return getattr(self, "island_kw_home", 0.0) * getattr(self, "island_n", {}).get(p, 0)

    def _end_island(self, ts: datetime, out: TickOutput, reason: str) -> None:
        o = self.outage
        out.events.append(EventRecord(ts, "island_end", o.scope, {
            "reason": reason, "homes": o.island_homes, "customer_hours": round(o.island_customer_h, 2),
            "energy_kwh": round(o.island_kwh, 2), "minutes": round((ts - o.start).total_seconds() / 60.0, 1)}))
        o.island = False
        out.island_limit_w = {p: 0.0 for p in PHASES}

    def _island_limits(self, available_kw: dict, allocations) -> dict:
        """W per island home on each islanded phase: what the block has left after the critical premises, shared
        equally, never above the essential cap."""
        out = {}
        for p in PHASES:
            n = self.island_n.get(p, 0)
            if p not in self.outage.phases or not n:
                out[p] = 0.0
                continue
            left = available_kw[p] - sum(a.allocated_kw for a in allocations if a.phase == p)
            out[p] = 1000.0 * max(0.0, min(self.island_kw_home, left / n))
        return out

    # ---- day-ahead inputs -------------------------------------------------

    def start_day(self, plan_date, forecast_p50: dict[str, np.ndarray], plan_kw: Optional[dict] = None,
                  price_shift_kw: Optional[dict] = None, limit_kw: Optional[dict] = None,
                  charge_limit_kw: Optional[dict] = None) -> None:
        """`price_shift_kw` / `limit_kw` / `charge_limit_kw` per phase: the final design's controls from the
        approved plan (gateway/orchestrator/design.py); charge_limit_kw is per interval, NaN where unused."""
        self.plan_kw = {p: np.asarray(v, dtype=float) for p, v in (plan_kw or {}).items()}
        self.price_shift = {p: np.asarray(v, dtype=float) for p, v in (price_shift_kw or {}).items()}
        self.limit_kw = dict(limit_kw or {})
        self.charge_limit = {p: np.asarray(v, dtype=float) for p, v in (charge_limit_kw or {}).items()}
        self.day_ts = day_intervals(plan_date)
        self.local_hour = local_hours(self.day_ts)
        self.forecast_p50 = {p: np.asarray(v, dtype=float) for p, v in forecast_p50.items()}
        self.bias = {p: 0.0 for p in PHASES}

    def _charge_limit(self, p: str, i: int) -> Optional[float]:
        cl = getattr(self, "charge_limit", {}).get(p)     # a controller restored from an older checkpoint has none
        return None if cl is None or i >= len(cl) or not np.isfinite(cl[i]) else float(cl[i])

    def interval_index(self, interval_start: datetime) -> Optional[int]:
        """Index of the interval that starts at `interval_start`, or None
        if it isn't a boundary of the planned day."""
        end = pd.Timestamp(interval_start) + INTERVAL
        hits = np.where(self.day_ts == end)[0] if self.day_ts is not None else []
        return int(hits[0]) if len(hits) else None

    # ---- C7: Pre-outage on a DISCOM notice -------------------------------

    def announce_load_shedding(self, notice_ts: datetime, start: datetime, end: datetime,
                               reason: str = "", quiet: bool = False) -> TickOutput:
        cut_h = (end - start).total_seconds() / 3600.0
        reserve = {}
        for p, block in self.blocks.items():
            kw = float((self.premises.loc[self.premises["phase"] == p, "max_current_a"] * self.nominal_v_ln / 1000.0).sum())
            if self._island_on():
                kw += self._island_kw(p)         # every home's essential supply through the cut
            reserve[p] = pre_outage_reserve_soc(block, kw, cut_h)
        self.notice = _Notice(notice_ts, start, end, reason, reserve)
        # `quiet`: a notice that an earlier day's run already announced (a cut that spans midnight), picked up again by the
        # new day's controller: it still raises the reserve, but households are not told a second time.
        out = TickOutput(events=[] if quiet else [EventRecord(notice_ts, "load_shedding_notice", "upstream", {
            "scheduled_start": start.isoformat(), "scheduled_end": end.isoformat(), "reason": reason,
            "reserve_soc": reserve}, source="discom")])
        if self.mode.mode == "normal":
            self.mode, tr = transition(self.mode, notice_ts, pre_outage_risk=True)
            tr.reason = "DISCOM load-shedding notice"
            out.transitions.append(tr)
        return out

    def cancel_load_shedding(self, ts: datetime, reason: str = "the DISCOM cancelled the cut") -> TickOutput:
        """The announced cut is off: stand the reserve down. An outage that has already begun is not touched."""
        out = TickOutput()
        if self.notice is None:
            return out
        self.notice = None
        if self.mode.mode == "pre_outage" and self.outage is None:
            self.mode, tr = transition(self.mode, ts, risk_cleared=True)
            tr.reason = reason
            out.transitions.append(tr)
        return out

    # ---- C9: sensor events ------------------------------------------------

    def set_supply(self, sensor_id: str, present: bool) -> None:
        if sensor_id in self.supply:
            self.supply[sensor_id] = present

    def __setstate__(self, state: dict) -> None:
        """A checkpoint written before the inverter signal existed still loads (a gateway upgraded mid-day)."""
        self.__dict__.update(state)
        self.__dict__.setdefault("inv_grid", {p: True for p in PHASES})
        self.__dict__.setdefault("_inv_absent", {p: 0 for p in PHASES})
        self.__dict__.setdefault("_sensors_of", {p: list(self.sensors.loc[self.sensors["phase"] == p, "id"]) for p in PHASES})
        self.__dict__.setdefault("island_kw_home", 0.0)
        self.__dict__.setdefault("line_clear", False)
        self.__dict__.setdefault("island_n", {p: 0 for p in PHASES})

    def set_inverter_grid(self, phase: str, present: bool) -> bool:
        """One look at an inverter's own grid-present reading. Returns True if what the controller believes about that
        phase's grid changed (so the outage logic should run now)."""
        if present:
            self._inv_absent[phase] = 0
            if self.inv_grid[phase]:
                return False
            self.inv_grid[phase] = True
            for sid in self._sensors_of[phase]:     # the busbar has supply again: whatever was down on its word is not
                self.supply[sid] = True             # still, and a sensor still dark will say so in its next report
            return True
        self._inv_absent[phase] += 1
        corroborated = any(not self.supply[sid] for sid in self._sensors_of[phase])
        if self.inv_grid[phase] and (corroborated or self._inv_absent[phase] >= INVERTER_CONFIRM):
            self.inv_grid[phase] = False
            return True
        return False

    def _effective_supply(self) -> dict[str, bool]:
        """The sensors' picture, with every sensor on a phase whose inverter has lost the grid counted as dark: the
        busbar is upstream of them all."""
        eff = dict(self.supply)
        for p, ok in self.inv_grid.items():
            if not ok:
                for sid in self._sensors_of[p]:
                    eff[sid] = False
        return eff

    def islanded_phases(self) -> list[str]:
        return list(self.outage.phases) if self.outage else []

    def _phases_for_scope(self, scope: str) -> list[str]:
        if scope == "upstream":
            return list(PHASES)
        if scope.startswith("phase:"):
            return [scope.split(":", 1)[1]]
        return []  # a local fault downstream of the busbar: the block still sees the grid

    def _allocate(self, ts: datetime, soc: dict[str, float]):
        remaining_h = max(DT_H, (self.outage.expected_end - ts).total_seconds() / 3600.0)
        available_kwh, available_kw = {}, {}
        for p in PHASES:
            block = self.blocks[p]
            if p in self.outage.phases:
                available_kwh[p] = max(0.0, soc[p] - SOC_BACKUP_FLOOR) * block.capacity_kwh * block.efficiency
                available_kw[p] = min(block.power_kw, available_kwh[p] / remaining_h)
            else:
                available_kwh[p], available_kw[p] = 0.0, 0.0
        phase_by_hh = dict(zip(self.premises["household_id"], self.premises["phase"]))
        allocations = allocate_backup_power(self.premises[["household_id", "priority_class", "max_current_a"]],
                                            phase_by_hh, available_kw, self.nominal_v_ln)
        limits = {a.household_id: (a.allocated_kw * 1000.0 / self.nominal_v_ln if a.phase in self.outage.phases else 0.0)
                  for a in allocations}
        self._last_available_kw = available_kw
        return allocations, limits, available_kwh

    def _island_account(self, ts: datetime, soc: dict) -> None:
        """Customer-hours and energy on essential supply since the last tick (what the limits allowed)."""
        o = self.outage
        if o is None or not o.island or o.last_ts is None:
            return
        h = max(0.0, (ts - o.last_ts).total_seconds() / 3600.0)
        lim = getattr(self, "_island_w", {})
        o.island_customer_h += h * sum(self.island_n.get(p, 0) for p in o.phases if lim.get(p, 0) > 0)
        o.island_kwh += h * sum(self.island_n.get(p, 0) * lim.get(p, 0) / 1000.0 for p in o.phases)

    def on_tick(self, ts: datetime, soc: dict[str, float]) -> TickOutput:
        """C9 at every tick: detect grid loss / return from the sensor
        picture, run Backup allocation, stage Restoration, and clear a
        Pre-outage whose cut window passed without one."""
        out = TickOutput()
        picture = classify_outage(self.sensors, self._effective_supply())

        if self.outage is None and picture is not None:
            cls, scope = picture
            phases = self._phases_for_scope(scope)
            if phases:
                n = self.notice
                planned = n is not None and n.start - INTERVAL <= ts <= n.end
                cause = "load_shedding" if planned else CAUSE_BY_CLASS[cls]
                expected_end = n.end if planned else ts + UNPLANNED_EXPECTED
                self.outage = _Outage(ts, scope, cause, planned, phases, expected_end)
                self.mode, tr = transition(self.mode, ts, grid_lost=True)
                tr.reason = f"grid lost ({cause.replace('_', ' ')}, {scope})"
                out.transitions.append(tr)
                down = sorted(s for s, up in self.supply.items() if not up) + [f"INV-{p}" for p in PHASES if not self.inv_grid[p]]
                out.events.append(EventRecord(ts, "grid_loss", scope, {"cause": cause, "detected_by": down,
                                                                       "expected_end": expected_end.isoformat()}))
                allocations, limits, available_kwh = self._allocate(ts, soc)
                served = [a for a in allocations if a.phase in phases]
                out.events.append(EventRecord(ts, "backup_start", scope, {
                    "n_premises": len(served), "total_kw": sum(a.allocated_kw for a in served),
                    "premises": [{"household_id": a.household_id, "phase": a.phase, "allocated_kw": a.allocated_kw,
                                  "max_kw": a.max_kw, "priority_class": a.priority_class} for a in served],
                    "soc_at_loss": {p: soc[p] for p in phases},
                    "available_kwh_by_phase": {p: available_kwh[p] for p in phases},
                }))
                out.premise_limits_a = limits
                n_isl = sum(self.island_n.get(p, 0) for p in phases)
                if n_isl and getattr(self, "island_kw_home", 0.0) > 0:
                    if self.line_clear:
                        out.events.append(EventRecord(ts, "island_blocked", scope, {
                            "reason": "line clearance in force", "homes": n_isl}))
                    else:
                        self.outage.island, self.outage.island_homes, self.outage.last_ts = True, n_isl, ts
                        self._island_w = out.island_limit_w = self._island_limits(self._last_available_kw, allocations)
                        out.events.append(EventRecord(ts, "island_start", scope, {
                            "homes": n_isl, "homes_by_phase": {p: self.island_n.get(p, 0) for p in phases},
                            "cap_w": round(1000 * self.island_kw_home), "limit_w_by_phase": {
                                p: round(out.island_limit_w[p]) for p in phases}}))

        elif self.outage is not None and picture is None:
            if self.outage.island:
                self._island_account(ts, soc)
                self._end_island(ts, out, reason="grid returned")
            out.events.append(EventRecord(ts, "grid_return", self.outage.scope, {"cause": self.outage.cause}))
            self.mode, tr = transition(self.mode, ts, grid_returned=True)
            out.transitions.append(tr)
            served = self.premises[self.premises["phase"].isin(self.outage.phases)]
            batches = stage_restoration(served[["household_id", "priority_class", "max_current_a"]])
            for k, batch in enumerate(batches):
                out.events.append(EventRecord(ts + k * RESTORATION_BATCH_GAP, "restore", self.outage.scope,
                                              {"batch": k, "household_ids": batch}))
            done = ts + max(1, len(batches)) * RESTORATION_BATCH_GAP
            out.events.append(EventRecord(done, "backup_end", self.outage.scope, {}))
            self.mode, tr = transition(self.mode, done, restoration_complete=True)
            out.transitions.append(tr)
            out.premise_limits_a = {h: 0.0 for h in self.premises["household_id"]}
            self.outage = None
            if self.notice is not None and ts >= self.notice.start:
                self.notice = None

        elif self.outage is not None:
            if not self.outage.planned and ts >= self.outage.expected_end:
                self.outage.expected_end = ts + UNPLANNED_EXTENSION
            allocations, out.premise_limits_a, _ = self._allocate(ts, soc)
            if self.outage.island:
                self._island_account(ts, soc)
                self.outage.last_ts = ts
                self._island_w = out.island_limit_w = self._island_limits(self._last_available_kw, allocations)
                if not any(v > 0 for v in out.island_limit_w.values()):
                    self._end_island(ts, out, reason="battery at its backup floor")

        if self.outage is None and self.notice is not None and ts > self.notice.end:
            if self.mode.mode == "pre_outage":
                self.mode, tr = transition(self.mode, ts, risk_cleared=True)
                tr.reason = "announced cut window passed"
                out.transitions.append(tr)
            self.notice = None
        return out

    # ---- C7: live correction at an interval boundary ---------------------

    def decide(self, i: int, *, load_kw: dict, busbar_v_pu: dict, far_end_v_pu: dict,
               soc: dict) -> dict[str, Decision]:
        pre_outage = self.mode.mode == "pre_outage"
        islanded = set(self.islanded_phases())
        decisions = {}
        for p in PHASES:
            block = self.blocks[p]
            if p in islanded:
                # The inverter has anti-islanded onto its backup port (IEC 62116);
                # its grid port is not LEO's to command until the grid returns.
                decisions[p] = Decision(0.0, None, "backup")
                continue
            reserve = self.notice.reserve_soc[p] if (pre_outage and self.notice) else 0.0
            decisions[p], self.bias[p] = live_decision(
                i, load_kw=load_kw.get(p), busbar_v_pu=busbar_v_pu[p], far_end_v_pu=far_end_v_pu[p],
                soc=soc[p], block=block, dvdp_pu_per_kw=self.dvdp[p], v_limit_pu=self.v_limit_pu,
                forecast_p50_kw=self.forecast_p50[p], bias_kw=self.bias[p], local_hour=self.local_hour,
                pre_outage=pre_outage, reserve_soc=reserve,
                plan_kw=self.plan_kw.get(p), policy=self.policy, params=self.params,
                price_shift_kw=getattr(self, "price_shift", {}).get(p), limit_kw=getattr(self, "limit_kw", {}).get(p),
                charge_limit_kw=self._charge_limit(p, i))
        return decisions


__all__ = [
    "DEFAULT_POLICY", "POLICIES", "PolicyParams", "BlockSpec", "Controller", "Decision", "EventRecord", "ModeTransition", "TickOutput", "day_intervals",
    "live_decision", "local_hours", "pre_outage_reserve_soc",
]

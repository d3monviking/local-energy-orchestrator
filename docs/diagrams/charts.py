"""Data-driven figures for the write-up (final design, round 7).

  04_energy_day.png      peak day (27 Apr), demo DT: transformer loading per phase with and
                         without LEO, battery charge/discharge, smart-plug shift (recorded runs, Postgres)
  05_money_flow.png      operator and BESCOM per year, peri-urban 100 kVA DT with islanding
  09_deal_zone.png       the fee per evening kWh: what the operator needs for 12% vs the most BESCOM can pay
  11_returns_by_dt.png   operator IRR by DT, with and without islanding, against the 12-14% target

Money figures are the final-design results in README.md (Unit economics) and docs/results_r7.md
(r7_fix / r7_fix_isl, eval/reports/r7_report.py); they are typed in here because eval/results/r7_*.json
is not committed. Change them together with the README.

Run: POSTGRES_PORT=5433 python docs/diagrams/charts.py
"""
import os
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import psycopg2

HERE = Path(__file__).resolve().parent
IST = pd.Timedelta(hours=5, minutes=30)
plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 11, "axes.spines.top": False, "axes.spines.right": False})
BLUE, GREY, GREEN, AMBER, RED, PURPLE = "#0969da", "#8c959f", "#1a7f37", "#bf8700", "#cf222e", "#8250df"


def save(fig, name):
    fig.tight_layout()
    fig.savefig(HERE / f"{name}.png", dpi=200)
    fig.savefig(HERE / f"{name}.svg")
    plt.close(fig)
    print("written", name)


# ------------------------------------------------------------------ 04 peak day
def energy_day():
    conn = psycopg2.connect(host="localhost", port=int(os.environ.get("POSTGRES_PORT", 5433)), user="leo", password="leo", dbname="leo")
    q = """SELECT ts_end, phase::text AS phase, loading_pct FROM network_result
           WHERE run_id = %s AND NOT is_forecast AND loading_pct IS NOT NULL AND loading_pct <> 'NaN'
             AND bus_id = (SELECT id FROM bus WHERE is_transformer LIMIT 1) ORDER BY ts_end"""

    def load(run):
        df = pd.read_sql(q, conn, params=(run,))
        df["ts"] = pd.to_datetime(df["ts_end"], utc=True).dt.tz_localize(None) + IST
        df = df[df["ts"].dt.date == pd.Timestamp("2026-04-27").date()]
        return df.pivot_table(index="ts", columns="phase", values="loading_pct")

    base, leo = load("baseline"), load("normal")
    d = pd.read_sql("SELECT ts_end, sum(actual_kw) AS kw FROM dispatch WHERE run_id='normal' GROUP BY ts_end ORDER BY ts_end", conn)
    d["ts"] = pd.to_datetime(d["ts_end"], utc=True).dt.tz_localize(None) + IST
    d = d[d["ts"].dt.date == pd.Timestamp("2026-04-27").date()]
    shift = pd.read_sql("SELECT payload FROM event WHERE run_id='normal' AND kind='dr_auto_shift'", conn)
    hrs = lambda idx: idx.hour + idx.minute / 60.0

    fig, (ax, bx) = plt.subplots(2, 1, figsize=(13, 7.2), sharex=True, gridspec_kw={"height_ratios": [2.2, 1]})
    worst = base.max().idxmax()
    for ph in base.columns:
        lw, a = (2.4, 1.0) if ph == worst else (1.2, 0.55)
        ax.plot(hrs(base.index), base[ph], color=GREY, lw=lw, alpha=a, label=f"Without LEO, phase {ph}" if ph == worst else None)
        ax.plot(hrs(leo.index), leo[ph], color=BLUE, lw=lw, alpha=a, label=f"With LEO, phase {ph}" if ph == worst else None)
    ax.plot([], [], color=GREY, lw=1.2, alpha=.55, label="other phases (thin)")
    ax.axhline(100, color=RED, ls="--", lw=1.2)
    ax.text(5.6, 101.5, "Transformer rating (per phase)", color=RED, fontsize=10)
    ax.axhline(90, color=AMBER, ls=":", lw=1.1)
    ax.text(5.6, 86.5, "Charging held below 90% of rating", color="#7d4e00", fontsize=9.5)
    ax.set_ylabel("% of rating")
    ax.set_ylim(0, max(base.max().max(), leo.max().max()) * 1.12)
    ax.set_title("Peak day, 27 April, overloaded 100 kVA demo transformer (180 homes): loading of each phase",
                 loc="left", fontsize=12.5, fontweight="bold")
    ax.legend(loc="upper left", frameon=False, fontsize=9.5)

    x = hrs(pd.DatetimeIndex(d["ts"])); kw = d["kw"].to_numpy()
    bx.fill_between(x, 0, np.clip(kw, 0, None), color=GREEN, alpha=.45, step="pre", label="Batteries discharging")
    bx.fill_between(x, 0, np.clip(kw, None, 0), color=AMBER, alpha=.45, step="pre", label="Batteries charging")
    if len(shift):
        p = shift.iloc[0]["payload"]
        s, h = p["slot_ist"], p.get("slot_hours", 1.0)
        for a_ in (ax, bx):
            a_.axvspan(s, s + h, color=AMBER, alpha=.10)
        n = p.get("homes_by_appliance", {})
        lab = "Smart plugs run " + ", ".join(f"{v} {k}{'s' if v > 1 and k != 'ev' else ''}".replace("ev", "EV chargers") for k, v in n.items()) + " here"
        bx.annotate(lab, (s + h / 2, kw.min() * 0.85 if kw.min() < 0 else 2), ha="center", fontsize=9, color="#7d4e00")
    bx.axhline(0, color="#57606a", lw=.8)
    bx.set_ylabel("kW (3 blocks)")
    bx.legend(loc="upper left", frameon=False, fontsize=9.5)
    bx.set_xlim(5.5, 24); bx.set_xticks(range(6, 25, 2)); bx.set_xticklabels([f"{h:02d}:00" for h in range(6, 25, 2)])
    save(fig, "04_energy_day")
    print("  worst phase %s: %.1f%% -> %.1f%%" % (worst, base[worst].max(), leo.max().max()))


# ---------------------------------------------------- 05 money flow (README, Unit economics)
OPERATOR = [("BESCOM capacity\npayment (30.2 kW\n× ₹2,000)", 60428), ("BESCOM evening-\nenergy fee (43,472\nkWh × ₹6.87)", 298845),
            ("Backup fees\nfrom critical\npremises", 11757), ("Paid to\nhouseholds", -3040), ("Operating\ncost", -48984)]
BESCOM = [("Power purchase\navoided (each hour\nat IEX price)", 272348), ("DFPO shortfall\npenalty\navoided", 60428),
          ("Paid to the\noperator", -359273)]


def waterfall(ax, items, total_label, title, color_pos, unit=1e5):
    run, xs = 0.0, []
    for i, (lab, v) in enumerate(items):
        v /= unit
        ax.bar(i, v, bottom=run if v >= 0 else run + v, color=color_pos if v >= 0 else RED, alpha=.85, width=.62)
        y, va = (run + v + .06, "bottom") if v >= 0 else (run + v - .06, "top")
        ax.text(i, y, f"{'+' if v >= 0 else '−'}₹{abs(v):.2f} L", ha="center", va=va, fontsize=9.5)
        run += v; xs.append(lab)
    i = len(items)
    ax.bar(i, run, color=BLUE if run >= 0 else RED, width=.62)
    ax.text(i, run + .06 if run >= 0 else run - .06, f"₹{run:.2f} L" if run >= 0 else f"−₹{-run:.2f} L", ha="center", va="bottom" if run >= 0 else "top", fontsize=10, fontweight="bold")
    xs.append(total_label)
    ax.set_xticks(range(len(xs))); ax.set_xticklabels(xs, fontsize=8.6)
    ax.axhline(0, color="#57606a", lw=.8)
    ax.set_title(title, loc="left", fontsize=11.5, fontweight="bold")
    ax.set_ylabel("₹ lakh per year")


def money_flow():
    fig, (a, b) = plt.subplots(1, 2, figsize=(14, 5.4), gridspec_kw={"width_ratios": [6, 4]})
    waterfall(a, OPERATOR, "Net cash:\nrepays ₹17.5 L\ncapex (~5.5 yr)", "Operator, year 1", GREEN)
    waterfall(b, BESCOM, "Year-1 net\n(10-yr NPV\n+₹2.68 L)", "BESCOM, year 1", PURPLE)
    fig.suptitle("Who pays whom: peri-urban 100 kVA DT, 150 homes, with islanding, fee set so the operator earns 12%",
                 x=0.01, ha="left", fontsize=12.5, fontweight="bold")
    save(fig, "05_money_flow")


# ------------------------------------------------------------------ 09 deal zone
def deal_zone():
    fig, ax = plt.subplots(figsize=(12, 3.4))
    lo, hi = 6.87, 7.88
    ax.barh(0, hi - lo, left=lo, height=.5, color=GREEN, alpha=.35)
    ax.axvline(lo, color=BLUE, lw=2.2); ax.axvline(hi, color=PURPLE, lw=2.2)
    ax.text(lo - .05, .42, "₹6.87: the operator\nearns 12%", ha="right", va="top", color=BLUE, fontsize=10)
    ax.text(hi + .05, .42, "₹7.88: the most BESCOM\ncan pay and still gain", ha="left", va="top", color=PURPLE, fontsize=10)
    ax.text((lo + hi) / 2, 0, "deal zone", ha="center", va="center", fontsize=11, fontweight="bold", color="#116329")
    ax.text((lo + hi) / 2, -.42, "BESCOM recovers the fee through its tariff if the programme passes the Total Resource Cost test", ha="center", fontsize=9, color="#57606a",
            bbox=dict(facecolor="white", edgecolor="none", pad=2))
    ax.set_xlim(5.5, 9.2); ax.set_ylim(-.55, .55); ax.set_yticks([])
    ax.set_xlabel("Fee per verified evening kWh (₹), on top of ₹2,000 per verified kW-year")
    ax.set_title("Deal zone: peri-urban 100 kVA DT with islanding", loc="left", fontsize=12, fontweight="bold")
    save(fig, "09_deal_zone")


# --------------------------------------------------------------- 11 IRR by DT
DTS = [("Rural 63 kVA\n(1.5× battery)", 15.2, 17.8), ("Peri-urban\n100 kVA", 15.4, 18.2), ("Peri-urban 100 kVA,\noverloaded (demo)", 13.4, 16.4),
       ("Urban\n250 kVA", 16.3, 18.1), ("Urban 250 kVA,\noverloaded", 13.5, 15.7), ("Rural 63 kVA,\noverloaded", 10.2, 12.7),
       ("Peri-urban 100 kVA\nat 148%", 2.2, 5.8)]


def returns_by_dt():
    fig, ax = plt.subplots(figsize=(13, 4.8))
    x = np.arange(len(DTS)); w = .38
    a = ax.bar(x - w / 2, [d[1] for d in DTS], w, color=BLUE, label="with islanding (base case)")
    b = ax.bar(x + w / 2, [d[2] for d in DTS], w, color="#9ecbff", label="without islanding")
    for bars in (a, b):
        for r in bars:
            ax.text(r.get_x() + r.get_width() / 2, r.get_height() + .25, f"{r.get_height():.1f}", ha="center", fontsize=8.6)
    ax.axhspan(12, 14, color=GREEN, alpha=.10)
    ax.axhline(12, color=GREEN, ls="--", lw=1.1); ax.axhline(14, color=GREEN, ls="--", lw=1.1)
    ax.set_xlim(-.6, len(DTS) + 1.1)
    ax.text(len(DTS) - .4, 11.6, "12%: blended cost\nof capital (our\nestimate)", ha="left", va="top", fontsize=9, color="#116329")
    ax.text(len(DTS) - .4, 14.4, "14%: hurdle\n(regulated return\non equity, CERC,\nKERC)", ha="left", va="bottom", fontsize=9, color="#116329")
    ax.set_xticks(x); ax.set_xticklabels([d[0] for d in DTS], fontsize=8.8)
    ax.set_ylabel("Operator project IRR, % (10 years)")
    ax.set_ylim(0, 21)
    ax.axvline(4.5, color="#d0d7de", lw=1)
    ax.text(4.6, 19.0, "below the 12% target (the 148% DT\nneeds augmentation, not a battery)", fontsize=9, color="#57606a")
    ax.set_title("Operator return by transformer, at BESCOM's maximum fee", loc="left", fontsize=12.5, fontweight="bold")
    ax.legend(loc="upper left", frameon=False, fontsize=9.5)
    save(fig, "11_returns_by_dt")


if __name__ == "__main__":
    money_flow()
    deal_zone()
    returns_by_dt()
    energy_day()

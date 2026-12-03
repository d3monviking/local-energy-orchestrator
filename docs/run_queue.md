# Long runs queued (run overnight, detached; lanes x workers <= 9)

1. **Overload share of transformer failures (user story).** Today every simulated failure is thermal ageing, and the
   hidden load is fitted so thermal failures alone reach BESCOM's rate. If only a share s of failures are overload-driven,
   re-fit `unrecorded_load_frac` so the thermal rate = s x BESCOM rate (s = 0.3, 0.5; 1.0 is the current fit), then rerun
   baseline + leo_60_15 (plain) + leo_60_15_px per region. Report failure %, outage hours, low-voltage hours, overload for each s.
   Non-overload failures (1 - s) x rate are added back unchanged by LEO.
2. **DR on system-peak evenings.** New config: DR events on Karnataka's peak-stress evenings (March-April, plus the top
   system-price evenings), offered to every eligible home (not just enough to cover the DT overload), real incentive
   (bandit value at the evening IEX price), verified at transformer level by LEO's sensors with a holdout. Configs:
   dr_system (no battery) and leo_60_15 + dr_system. Needs a sweep.py change (event-day rule, offer sizing, value).
3. Economics-only (minutes, no sim): household payout only for real contributions (solar absorbed, DR responses) instead of
   the 20% budget; repair time 24 h; rerun r3report.
4. **Huang et al. reference-trajectory planner (now gateway/orchestrator/planner_irt.py; results in docs/results_r4.md).** Built but never run in the sweeps or the live
   gateway (too slow with per-interval power-flow limits). Try it as the dispatch with IEX prices in place of ToD, a fixed
   per-phase rating limit (no extra power flows) and an overload penalty, against plain and price-aware, on one region
   first. It is the principled version of "price-aware without hurting the transformer".
5. Economics only: "smart meters arrive" DR scenario (no per-transformer hardware for DR-only) and the CEEW market stack
   (DFPO + energy + location availability X + emergency) for operator-owned and BESCOM-owned; battery price range at
   Indian bulk prices alongside Rs 5,000/kWh.

All five ran on 2026-12-04; results in docs/results_r4.md.

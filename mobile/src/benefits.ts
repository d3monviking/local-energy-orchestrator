// What every home on the transformer gets, which isn't cash: the yearly
// reliability figures for the peri-urban setting (100 kVA, 150 homes, the
// demo transformer) from web/public/final_design.json, written by
// eval/reports/final_summary.py. Update these when that file changes.
export const BENEFITS = {
  failurePctPerYear: { noLeo: 6.62, leo: 1.75 },
  lowVoltageCustomerHours: { noLeo: 63942, leo: 45920 },
  criticalPremisePct: 100,
};

/** Percentage cut from without LEO to with LEO, rounded. */
export const cutPct = ({ noLeo, leo }: { noLeo: number; leo: number }) => Math.round((1 - leo / noLeo) * 100);

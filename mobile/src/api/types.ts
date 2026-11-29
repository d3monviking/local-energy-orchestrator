// Types for the household API (contracts/api_household.md, C-3).
// Money in paise, energy in kWh, power in kW, times ISO 8601 UTC.

export type Lang = 'en' | 'kn';

export type Run = {
  run_id: string;
  scenario: string;
  leo_enabled: boolean;
  sim_start: string;
  sim_end: string;
  notes: string | null;
};

export type DemoHousehold = {
  household_id: string;
  role: 'dr_participant' | 'pv_home' | 'pump_home' | 'ac_home' | 'backup_premise';
  description: string;
  phase: 'R' | 'Y' | 'B' | null;
};

export type Outage = { since: string; expected_end: string | null; cause: string | null; planned: boolean };
export type Backup = { since: string; limit_a: number; limit_kw: number; drawn_kwh: number };
export type Tonight = {
  peak_start: string;
  peak_end: string;
  peak_kw: number;
  transformer_kva: number;
  stress: 'low' | 'medium' | 'high';
};

export type Home = {
  household_id: string;
  phase: string;
  lang: Lang;
  run_id: string;
  at: string | null;
  grid: 'on' | 'outage' | 'backup';
  outage: Outage | null;
  backup: Backup | null;
  tonight: Tonight | null;
  is_backup_premise: boolean;
  next_action: { kind: string; id: string | null; title: string } | null;
  tip: string;
};

export type AlertAction =
  | { action: 'accept' | 'decline'; event_id: string }
  | { action: 'override'; event_id: 'AUTO-AC' | 'AUTO-PUMP' }
  | { action: 'ack' };

export type Alert = {
  id: number;
  kind: string;
  channel: 'app';
  lang: Lang;
  body: string;
  sent_at: string;
  read: boolean;
  actions: AlertAction[];
};

export type SmsOffer = {
  event_id: string;
  kind: 'sms_offer';
  level_rs: number;
  sent_at: string;
  window_start: string;
  window_end: string;
  status: 'open' | 'accepted' | 'declined' | 'expired';
  verified_kwh: number | null;
  paid_paise: number | null;
};

export type AutoEvent = {
  event_id: 'AUTO-AC' | 'AUTO-PUMP';
  kind: 'ac_event' | 'pump_shift';
  level_rs: number;
  sent_at: string;
  window_start: string;
  window_end: string;
  status: 'scheduled' | 'active' | 'completed' | 'overridden';
  overridden_at: string | null;
  can_override: boolean;
};

export type Offer = SmsOffer | AutoEvent;

export type Earnings = {
  total_paise: number;
  this_month_paise: number;
  by_type: Record<'dr_incentive' | 'absorption_payment' | 'discharge_rebate', number>;
  by_programme: Record<'sms_offer' | 'pump_shift' | 'ac_event', number>;
  entries: {
    date: string;
    type: string;
    programme: string | null;
    amount_paise: number;
    kwh: number | null;
    event_id: string | null;
  }[];
  backup_fees_paise?: number;
};

export type Usage = {
  date: string | null;
  intervals: { ts_end: string; import_kwh: number; export_kwh: number }[];
  total_import_kwh: number | null;
  total_export_kwh?: number | null;
  similar_homes_median_kwh: number | null;
  evening_share: number | null;
  reason?: string;
};

export type ConsentPurpose = 'meter_data_access' | 'dr_offers' | 'critical_premise_disclosure' | 'sensor_hosting';
export type Consent = { purpose: ConsentPurpose; granted: boolean; changed_at: string | null };

export type Programme = 'pump_smart_plug' | 'ac_ir_blaster' | 'sms_offers';
export type Enrolment = {
  id: number;
  programme: Programme;
  channel: string;
  status: 'requested' | 'installed' | 'cancelled';
  requested_at: string;
  updated_at: string;
};

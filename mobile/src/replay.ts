// Replay moments: points in a recorded day worth looking at, as IST
// clock times relative to the run's day. The API is asked for the world
// "as of" that moment (`at`). B6 adds play/scrub and following the
// operator console's shared replay clock (C-2).
import type { Lang, Run } from './api/types';

export type Moment = { key: string; label: Record<Lang, string>; dayOffset: number; istHour: number };

const MOMENTS: Moment[] = [
  { key: 'eve_before', dayOffset: -1, istHour: 21.85, label: { en: 'Evening before, 9:50 pm', kn: 'ಹಿಂದಿನ ಸಂಜೆ, ರಾತ್ರಿ 9:50' } },
  { key: 'night_before', dayOffset: -1, istHour: 23.6, label: { en: 'Night before, 11:35 pm', kn: 'ಹಿಂದಿನ ರಾತ್ರಿ, 11:35' } },
  { key: 'morning', dayOffset: 0, istHour: 10, label: { en: 'Morning, 10 am', kn: 'ಬೆಳಿಗ್ಗೆ 10' } },
  { key: 'afternoon', dayOffset: 0, istHour: 14.2, label: { en: 'Afternoon, 2:10 pm', kn: 'ಮಧ್ಯಾಹ್ನ 2:10' } },
  { key: 'peak', dayOffset: 0, istHour: 18, label: { en: 'Evening peak, 6 pm', kn: 'ಸಂಜೆಯ ಗರಿಷ್ಠ, 6' } },
  { key: 'cut', dayOffset: 0, istHour: 19.85, label: { en: 'Evening, 7:50 pm', kn: 'ಸಂಜೆ 7:50' } },
  { key: 'back', dayOffset: 0, istHour: 21.2, label: { en: 'Night, 9:12 pm', kn: 'ರಾತ್ರಿ 9:12' } },
  { key: 'next_morning', dayOffset: 1, istHour: 9.5, label: { en: 'Next morning, 9:30 am', kn: 'ಮರುದಿನ ಬೆಳಿಗ್ಗೆ 9:30' } },
];

const IST_OFFSET_MS = 5.5 * 3600 * 1000;

/** The run's calendar day (the simulator's days start at 00:00 UTC). */
function runDay(run: Run): { y: number; m: number; d: number } {
  const s = new Date(run.sim_start);
  return { y: s.getUTCFullYear(), m: s.getUTCMonth(), d: s.getUTCDate() };
}

export function momentTime(run: Run, m: Moment): string {
  const { y, m: mo, d } = runDay(run);
  const ms = Date.UTC(y, mo, d + m.dayOffset) + m.istHour * 3600 * 1000 - IST_OFFSET_MS;
  return new Date(Math.round(ms / 60000) * 60000).toISOString().replace('.000Z', 'Z');
}

export function momentsFor(run: Run): { key: string; label: Record<Lang, string>; at: string }[] {
  return MOMENTS.map((m) => ({ key: m.key, label: m.label, at: momentTime(run, m) }));
}

const MONTHS: Record<Lang, string[]> = {
  en: ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'],
  kn: ['ಜನ', 'ಫೆಬ್ರ', 'ಮಾರ್ಚ್', 'ಏಪ್ರಿ', 'ಮೇ', 'ಜೂನ್', 'ಜುಲೈ', 'ಆಗ', 'ಸೆಪ್ಟೆಂ', 'ಅಕ್ಟೋ', 'ನವೆಂ', 'ಡಿಸೆಂ'],
};

/** A calendar date ("2026-04-27") as "27 Apr". */
export function formatDay(date: string, lang: Lang): string {
  const [, m, d] = date.split('-').map(Number);
  return `${d} ${MONTHS[lang][m - 1]}`;
}

/** "27 Apr, 7:50 pm" in IST. */
export function formatIst(iso: string, lang: Lang, withDate = true): string {
  const t = new Date(new Date(iso).getTime() + IST_OFFSET_MS);
  const h = t.getUTCHours();
  const min = t.getUTCMinutes();
  const h12 = h % 12 || 12;
  const hm = min ? `${h12}:${String(min).padStart(2, '0')}` : `${h12}`;
  const date = `${t.getUTCDate()} ${MONTHS[lang][t.getUTCMonth()]}`;
  const time = lang === 'kn' ? hm : `${hm} ${h < 12 ? 'am' : 'pm'}`;
  return withDate ? `${date}, ${time}` : time;
}

export const RUN_LABELS: Record<string, Record<Lang, string>> = {
  normal: { en: 'Peak day with LEO', kn: 'LEO ಜೊತೆ ಗರಿಷ್ಠ ಬಳಕೆಯ ದಿನ' },
  baseline: { en: 'Peak day without LEO', kn: 'LEO ಇಲ್ಲದ ಗರಿಷ್ಠ ಬಳಕೆಯ ದಿನ' },
  outage: { en: 'Unplanned power cut', kn: 'ಅನಿರೀಕ್ಷಿತ ವಿದ್ಯುತ್ ಕಡಿತ' },
  load_shedding: { en: 'Scheduled power cut', kn: 'ನಿಗದಿತ ವಿದ್ಯುತ್ ಕಡಿತ' },
  surplus: { en: 'Sunny day with LEO', kn: 'LEO ಜೊತೆ ಬಿಸಿಲಿನ ದಿನ' },
  surplus_baseline: { en: 'Sunny day without LEO', kn: 'LEO ಇಲ್ಲದ ಬಿಸಿಲಿನ ದಿನ' },
  price_day: { en: 'Ordinary day with LEO', kn: 'LEO ಜೊತೆ ಸಾಮಾನ್ಯ ದಿನ' },
  price_day_baseline: { en: 'Ordinary day without LEO', kn: 'LEO ಇಲ್ಲದ ಸಾಮಾನ್ಯ ದಿನ' },
  night_charge: { en: 'Night-charging day with LEO', kn: 'LEO ಜೊತೆ ರಾತ್ರಿ ಚಾರ್ಜಿಂಗ್ ದಿನ' },
  night_charge_baseline: { en: 'Night-charging day without LEO', kn: 'LEO ಇಲ್ಲದ ರಾತ್ರಿ ಚಾರ್ಜಿಂಗ್ ದಿನ' },
};

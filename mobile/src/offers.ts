// How an offer or automated event is shown: icon, title, status pill,
// amount. Shared by Home, Offers, Alerts and the offer detail screen.
import { Droplets, Fan, HeartHandshake, Zap, type LucideIcon } from '@/icons';

import type { Offer } from './api/types';
import type { StringKey } from './i18n';
import type { Tone } from './components/ui';

export function isAppeal(o: Offer): boolean {
  return o.kind === 'sms_offer' && o.level_rs === 0;
}

/** Still ahead or under way: shown under "Open". */
export function isOpen(o: Offer): boolean {
  return o.status === 'open' || o.status === 'scheduled' || o.status === 'active';
}

export function offerIcon(o: Offer): { icon: LucideIcon; tone: Tone } {
  if (o.kind === 'pump_shift') return { icon: Droplets, tone: 'solar' };
  if (o.kind === 'ac_event') return { icon: Fan, tone: 'primary' };
  return isAppeal(o) ? { icon: HeartHandshake, tone: 'primary' } : { icon: Zap, tone: 'solar' };
}

export function offerTitleKey(o: Offer): StringKey {
  if (o.kind === 'sms_offer') return isAppeal(o) ? 'kind_appeal' : 'kind_sms_offer';
  return o.kind === 'ac_event' ? 'kind_ac_event' : 'kind_pump_shift';
}

export function offerStatus(o: Offer): { key: StringKey; tone: Tone } {
  if (o.kind === 'sms_offer') {
    // After settlement an accepted, paid offer shows its result.
    if (o.status === 'accepted' && o.verified_kwh !== null && !isAppeal(o)) {
      return (o.paid_paise ?? 0) > 0 ? { key: 'status_verified', tone: 'success' } : { key: 'status_noReduction', tone: 'neutral' };
    }
    return {
      open: { key: 'status_open', tone: 'warning' },
      accepted: { key: 'status_accepted', tone: 'success' },
      declined: { key: 'status_declined', tone: 'neutral' },
      expired: { key: 'status_expired', tone: 'neutral' },
    }[o.status] as { key: StringKey; tone: Tone };
  }
  return {
    scheduled: { key: 'status_scheduled', tone: 'primary' },
    active: { key: 'status_active', tone: 'warning' },
    completed: { key: 'status_completed', tone: 'success' },
    overridden: { key: 'status_overridden', tone: 'neutral' },
  }[o.status] as { key: StringKey; tone: Tone };
}

/** What the card shows on the right: the offer amount, or what was paid. */
export function offerAmountPaise(o: Offer): number | null {
  if (isAppeal(o)) return null;
  if (o.kind === 'sms_offer' && o.paid_paise !== null) return o.paid_paise;
  if (o.kind !== 'sms_offer' && o.status === 'overridden') return 0;
  return Math.round(o.level_rs * 100);
}

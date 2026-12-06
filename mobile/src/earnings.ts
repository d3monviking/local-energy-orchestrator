// Statement entries: which icon and colour each kind gets.
import type { Earnings } from '@/api/types';
import type { Tone } from '@/components/ui';
import { Droplets, Fan, ShieldCheck, Sun, Zap, type LucideIcon } from '@/icons';

type Entry = Earnings['entries'][number];

export function entryIcon(e: Pick<Entry, 'type' | 'programme'>): { icon: LucideIcon; tone: Tone } {
  if (e.type === 'backup_fee') return { icon: ShieldCheck, tone: 'warning' };
  if (e.type === 'absorption_payment') return { icon: Sun, tone: 'solar' };
  if (e.programme === 'pump_shift') return { icon: Droplets, tone: 'solar' };
  if (e.programme === 'ac_event') return { icon: Fan, tone: 'primary' };
  return { icon: Zap, tone: 'primary' };
}

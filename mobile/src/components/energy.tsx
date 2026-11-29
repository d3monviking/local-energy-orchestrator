// Forecast strip and community battery, shared by Home and (later) Community.
import { View } from 'react-native';

import type { Battery, Tonight } from '@/api/types';
import { BatteryCharging } from '@/icons';
import { useApp } from '@/state';
import { colors, radius, space, tint } from '@/theme';

import { Card, IconBox, Pill, T } from './ui';

type Hour = Tonight['hourly'][number];

function hourColor(h: Hour): string {
  if (h.p50_kw < 0) return colors.solar;                  // the transformer exports: solar surplus
  return h.stress === 'high' ? colors.danger : h.stress === 'medium' ? tint(colors.warning, 0.6) : colors.secondary;
}

const IST_MS = 5.5 * 3600e3;
const istLabel = (iso: string) => {
  const h = new Date(new Date(iso).getTime() + IST_MS).getUTCHours();
  return h === 0 ? '12a' : h === 12 ? '12p' : h < 12 ? `${h}a` : `${h - 12}p`;
};

/** The day-ahead forecast, one bar per hour, coloured by how busy the
 *  transformer will be; hours already past are faded, `at` is marked. */
export function ForecastStrip({ hourly, at }: { hourly: Hour[]; at: string | null }) {
  const { t } = useApp();
  if (hourly.length === 0) return null;
  const now = at ? new Date(at).getTime() : null;
  const first = new Date(hourly[0].start).getTime();
  const span = hourly.length * 3600e3;
  const marker = now !== null && now >= first && now <= first + span ? ((now - first) / span) * 100 : null;
  const ticks = hourly.filter((_, i) => i % 6 === 0);
  return (
    <View accessible accessibilityLabel={t('forecastStrip')}>
      <View style={{ flexDirection: 'row', height: 32, gap: 2 }}>
        {hourly.map((h) => {
          const past = now !== null && new Date(h.start).getTime() + 3600e3 <= now;
          return <View key={h.start} style={{ flex: 1, borderRadius: 3, backgroundColor: hourColor(h), opacity: past ? 0.35 : 1 }} />;
        })}
        {marker !== null ? (
          <View style={{ position: 'absolute', top: -4, bottom: -4, width: 2, borderRadius: 1, backgroundColor: colors.text, left: `${marker}%` }} />
        ) : null}
      </View>
      <View style={{ flexDirection: 'row', marginTop: 6 }}>
        {ticks.map((h) => <T key={h.start} size={10} mono color={colors.sub} style={{ flex: 1 }}>{istLabel(h.start)}</T>)}
      </View>
      <View style={{ flexDirection: 'row', flexWrap: 'wrap', columnGap: space.l, rowGap: 4, marginTop: space.s }}>
        {([['legendSurplus', colors.solar], ['legendNormal', colors.secondary], ['legendWatch', tint(colors.warning, 0.6)],
           ['legendStress', colors.danger]] as const).map(([k, c]) => (
          <View key={k} style={{ flexDirection: 'row', alignItems: 'center', gap: 6 }}>
            <View style={{ width: 10, height: 10, borderRadius: 2, backgroundColor: c }} />
            <T size={11} color={colors.sub}>{t(k)}</T>
          </View>
        ))}
      </View>
    </View>
  );
}

/** One battery block's charge as a bar, with what it is doing now. */
export function BatteryCard({ battery: b, title }: { battery: Battery; title?: string }) {
  const { t, td } = useApp();
  const fill = b.soc_pct >= 50 ? colors.success : b.soc_pct >= 25 ? colors.warning : colors.danger;
  return (
    <Card>
      <View style={{ flexDirection: 'row', alignItems: 'center', gap: space.m }}>
        <IconBox icon={BatteryCharging} tone={b.state === 'discharging' ? 'solar' : 'primary'} size={40} />
        <View style={{ flex: 1 }}>
          <T size={13} color={colors.sub}>{title ?? `${t('communityBattery')} · ${b.phase}`}</T>
          <T size={22} weight={700} mono>{b.soc_pct}%<T size={13} color={colors.sub}>  {b.kwh} / {b.capacity_kwh} kWh</T></T>
        </View>
        <Pill label={td(`battery_${b.state}`, b.state)} tone={b.state === 'discharging' ? 'solar' : b.state === 'charging' ? 'success' : 'neutral'} />
      </View>
      <View style={{ height: 8, borderRadius: radius.full, backgroundColor: colors.surface, overflow: 'hidden' }}>
        <View style={{ width: `${Math.min(100, Math.max(0, b.soc_pct))}%`, height: '100%', backgroundColor: fill }} />
      </View>
    </Card>
  );
}

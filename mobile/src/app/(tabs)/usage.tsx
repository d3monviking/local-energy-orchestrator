// My usage: the latest day of meter data (it arrives a day late).
import { Clock, Lightbulb, Sun } from '@/icons';
import { View } from 'react-native';

import { useApi } from '@/api/client';
import type { Usage } from '@/api/types';
import { Card, IconBox, Notice, PageHeader, ReplayBar, Screen, Section, Status, T } from '@/components/ui';
import { formatDay } from '@/replay';
import { useApp } from '@/state';
import { colors, radius, space, tint } from '@/theme';

const EVENING = [18, 22]; // IST hours, the API's evening_share window

/** 96 quarter-hours → 24 IST clock hours (by each interval's start). */
function hourly(u: Usage): { imp: number; exp: number }[] {
  const hours = Array.from({ length: 24 }, () => ({ imp: 0, exp: 0 }));
  for (const i of u.intervals) {
    const start = new Date(i.ts_end).getTime() - 15 * 60000 + 5.5 * 3600000;
    const h = new Date(start).getUTCHours();
    hours[h].imp += i.import_kwh;
    hours[h].exp += i.export_kwh;
  }
  return hours;
}

export default function UsageScreen() {
  const { household, t, lang } = useApp();
  const usage = useApi<Usage>(household ? `/api/household/${household.household_id}/usage` : null);
  const u = usage.data;

  return (
    <Screen safeTop onRefresh={usage.refresh} refreshing={usage.loading}>
      <PageHeader title={t('tabUsage')} subtitle={`${t('usageSub')} · ${t('phase')} ${household?.phase ?? '–'}`} />
      <ReplayBar />
      <Status api={usage} />

      {u && !u.date ? (
        <Section>
          <Notice icon={Clock} tone="neutral"><T size={14} color={colors.sub}>{t('usageNone')}</T>{u.reason ? <T size={12} color={colors.sub}>{u.reason}</T> : null}</Notice>
        </Section>
      ) : null}

      {u && u.date ? (
        <>
          <Section>
            <Notice icon={Clock} tone="neutral"><T size={12} color={colors.sub}>{t('freshness')} {formatDay(u.date, lang)}.</T></Notice>
          </Section>
          <Section><DayChart usage={u} /></Section>

          {u.evening_share !== null ? (
            <Section title={t('insights')}>
              <Card style={{ flexDirection: 'row', gap: space.m }}>
                <IconBox icon={Lightbulb} tone="danger" size={40} />
                <View style={{ flex: 1, gap: 2 }}>
                  <T size={14} weight={700}>{Math.round(u.evening_share * 100)}% {t('eveningShareTail')}</T>
                  <T size={12} color={colors.sub}>{t('eveningShareBody')}</T>
                </View>
              </Card>
            </Section>
          ) : null}

          {u.similar_homes_median_kwh !== null && u.total_import_kwh !== null ? (
            <Section title={t('compareTitle')}>
              <Card>
                <Compare label={t('you')} kwh={u.total_import_kwh} max={Math.max(u.total_import_kwh, u.similar_homes_median_kwh)} fill={colors.primary} />
                <Compare label={t('similarHomes')} kwh={u.similar_homes_median_kwh} max={Math.max(u.total_import_kwh, u.similar_homes_median_kwh)} fill={tint(colors.sub, 0.4)} />
              </Card>
            </Section>
          ) : null}
        </>
      ) : null}
    </Screen>
  );
}

function DayChart({ usage: u }: { usage: Usage }) {
  const { t, lang } = useApp();
  const hours = hourly(u);
  const max = Math.max(0.01, ...hours.map((h) => h.imp + h.exp));
  const exported = u.total_export_kwh ?? 0;
  return (
    <Card>
      <View style={{ flexDirection: 'row', alignItems: 'flex-end', justifyContent: 'space-between' }}>
        <View>
          <T size={12} color={colors.sub}>{t('usedOn')} {formatDay(u.date as string, lang)}</T>
          <T size={28} weight={700} mono>{(u.total_import_kwh ?? 0).toFixed(1)}<T size={14} color={colors.sub}> kWh</T></T>
        </View>
        {exported > 0 ? (
          <View style={{ alignItems: 'flex-end' }}>
            <View style={{ flexDirection: 'row', alignItems: 'center', gap: 4 }}>
              <Sun size={13} color={colors.solar} />
              <T size={12} color={colors.sub}>{t('solarExported')}</T>
            </View>
            <T size={17} weight={700} mono>{exported.toFixed(1)} kWh</T>
          </View>
        ) : null}
      </View>

      <View accessible accessibilityLabel={`${t('legendUsage')}, ${u.date}`}
        style={{ height: 140, flexDirection: 'row', alignItems: 'flex-end', gap: 3, marginTop: space.m }}>
        <View pointerEvents="none" style={{ position: 'absolute', top: 0, bottom: 0, left: `${(EVENING[0] / 24) * 100}%`,
                                            width: `${((EVENING[1] - EVENING[0]) / 24) * 100}%`, backgroundColor: tint(colors.danger, 0.07), borderRadius: radius.s }} />
        {hours.map((h, i) => {
          const evening = i >= EVENING[0] && i < EVENING[1];
          return (
            <View key={i} style={{ flex: 1, height: '100%', justifyContent: 'flex-end', gap: 2 }}>
              {h.exp > 0 ? <View style={{ height: `${(h.exp / max) * 100}%`, backgroundColor: colors.solar, borderTopLeftRadius: 3, borderTopRightRadius: 3 }} /> : null}
              <View style={{ height: `${(h.imp / max) * 100}%`, minHeight: 1, backgroundColor: evening ? colors.danger : colors.primary,
                             borderTopLeftRadius: 3, borderTopRightRadius: 3 }} />
            </View>
          );
        })}
      </View>
      <View style={{ flexDirection: 'row', justifyContent: 'space-between' }}>
        {['12a', '6a', '12p', '6p', '11p'].map((l) => <T key={l} size={10} mono color={colors.sub}>{l}</T>)}
      </View>
      <View style={{ flexDirection: 'row', flexWrap: 'wrap', columnGap: space.l, rowGap: space.xs }}>
        <Legend color={colors.primary} label={t('legendUsage')} />
        <Legend color={colors.danger} label={t('legendEvening')} />
        {exported > 0 ? <Legend color={colors.solar} label={t('legendSolar')} /> : null}
      </View>
    </Card>
  );
}

function Legend({ color, label }: { color: string; label: string }) {
  return (
    <View style={{ flexDirection: 'row', alignItems: 'center', gap: 6 }}>
      <View style={{ width: 10, height: 10, borderRadius: 2, backgroundColor: color }} />
      <T size={11} color={colors.sub}>{label}</T>
    </View>
  );
}

function Compare({ label, kwh, max, fill }: { label: string; kwh: number; max: number; fill: string }) {
  return (
    <View style={{ gap: 6, marginBottom: space.xs }}>
      <View style={{ flexDirection: 'row', justifyContent: 'space-between' }}>
        <T size={14}>{label}</T>
        <T size={14} weight={600} mono>{kwh.toFixed(1)} kWh</T>
      </View>
      <View style={{ height: 10, borderRadius: 5, backgroundColor: colors.surface }}>
        <View style={{ height: '100%', width: `${(kwh / max) * 100}%`, borderRadius: 5, backgroundColor: fill }} />
      </View>
    </View>
  );
}

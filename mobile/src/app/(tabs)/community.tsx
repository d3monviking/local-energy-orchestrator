// Community: the neighbourhood's battery, what every home gets (not cash),
// what LEO has paid out, the critical premises kept on backup, and what has
// happened today.
import { Activity, BatteryCharging, CalendarClock, Droplets, Fan, GraduationCap, HeartPulse, PowerOff, RotateCcw,
         ShieldCheck, Store, TriangleAlert, Users, Zap, type LucideIcon } from '@/icons';
import { View } from 'react-native';

import { useApi } from '@/api/client';
import { BENEFITS, cutPct } from '@/benefits';
import type { Community } from '@/api/types';
import { Card, IconBox, ListGroup, PageHeader, ReplayBar, rupees, Screen, Section, Status, T } from '@/components/ui';
import { fill } from '@/i18n';
import { formatIst } from '@/replay';
import { useApp } from '@/state';
import { colors, radius, space } from '@/theme';

const CATEGORY_ICON: Record<string, LucideIcon> = {
  health: HeartPulse, water: Droplets, education: GraduationCap, livelihood: Store,
};

const EVENT_ICON: Record<string, LucideIcon> = {
  load_shedding_notice: CalendarClock, grid_loss: PowerOff, grid_return: Zap, overload_trip: TriangleAlert,
  backup_start: ShieldCheck, island_start: ShieldCheck, island_end: PowerOff, restore: RotateCcw, dr_auto_ac: Fan, dr_auto_shift: Droplets, dr_event_start: Activity,
};

export default function CommunityScreen() {
  const { household, t, td, lang } = useApp();
  const api = useApi<Community>(household ? `/api/household/${household.household_id}/community` : null);
  const c = api.data;
  const myPhase = household?.phase;

  return (
    <Screen safeTop onRefresh={api.refresh} refreshing={api.loading}>
      <PageHeader title={t('tabCommunity')} subtitle={t('communitySub')} />
      <ReplayBar />
      <Status api={api} />

      {c ? (
        <>
          <Section title={t('communityBattery')}>
            {c.batteries.length === 0 ? (
              <Card><T color={colors.sub}>{t('noBattery')}</T></Card>
            ) : (
              <Card>
                <T size={13} color={colors.sub}>
                  {fill(t('batteryShared'), { kwh: c.batteries.reduce((s, b) => s + b.capacity_kwh, 0) })}
                </T>
                <View style={{ flexDirection: 'row', gap: space.s }}>
                  {c.batteries.map((b) => {
                    const mine = b.phase === myPhase;
                    const fillColor = b.soc_pct >= 50 ? colors.success : b.soc_pct >= 25 ? colors.warning : colors.danger;
                    return (
                      <View key={b.block_id} accessible accessibilityLabel={`${t('phase')} ${b.phase}, ${b.soc_pct}%, ${td(`battery_${b.state}`, b.state)}`}
                        style={{ flex: 1, borderRadius: radius.m, borderWidth: 1, padding: space.s + 2, gap: 6,
                                 borderColor: mine ? colors.primary : colors.border, backgroundColor: mine ? colors.secondary : colors.card }}>
                        <View style={{ flexDirection: 'row', justifyContent: 'space-between', alignItems: 'center' }}>
                          <T size={14} weight={700} mono>{b.phase}</T>
                          {mine ? <T size={10} weight={700} color={colors.primary}>{t('you')}</T> : null}
                        </View>
                        <View style={{ height: 56, borderRadius: radius.s, backgroundColor: colors.surface, overflow: 'hidden', justifyContent: 'flex-end' }}>
                          <View style={{ height: `${Math.min(100, Math.max(0, b.soc_pct))}%`, backgroundColor: fillColor, opacity: 0.85 }} />
                        </View>
                        <T size={17} weight={700} mono>{b.soc_pct}%</T>
                        <T size={11} color={colors.sub} lines={2}>{td(`battery_${b.state}`, b.state)}</T>
                      </View>
                    );
                  })}
                </View>
              </Card>
            )}
          </Section>

          <Section title={t('everyHomeTitle')}>
            <ListGroup>
              {([
                [ShieldCheck, fill(t('benefitFailures'), { pct: cutPct(BENEFITS.failurePctPerYear) }),
                  fill(t('benefitFailuresBody'), { from: BENEFITS.failurePctPerYear.noLeo.toFixed(1), to: BENEFITS.failurePctPerYear.leo.toFixed(1) })],
                [Zap, fill(t('benefitVoltage'), { pct: cutPct(BENEFITS.lowVoltageCustomerHours) }), t('benefitVoltageBody')],
                [HeartPulse, t('benefitCritical'), fill(t('benefitCriticalBody'), { pct: BENEFITS.criticalPremisePct })],
              ] as const).map(([Icon, title, body], i) => (
                <View key={title} style={{ flexDirection: 'row', alignItems: 'center', gap: space.m, paddingHorizontal: space.l,
                                           paddingVertical: space.m, borderTopWidth: i === 0 ? 0 : 1, borderTopColor: colors.border }}>
                  <IconBox icon={Icon} tone="success" size={40} />
                  <View style={{ flex: 1 }}>
                    <T size={15} weight={700}>{title}</T>
                    <T size={13} color={colors.sub}>{body}</T>
                  </View>
                </View>
              ))}
            </ListGroup>
            <T size={12} color={colors.sub}>{t('everyHomeNote')}</T>
          </Section>

          <Section title={t('togetherSoFar')}>
            <View style={{ flexDirection: 'row', gap: space.m }}>
              <Metric value={rupees(c.paid_out_paise)} label={t('paidToMembers')} />
              <Metric value={String(c.households_paid)} label={t('homesPaid')} />
            </View>
            <View style={{ flexDirection: 'row', gap: space.m }}>
              <Metric value={`${(c.backup.premise_minutes / 60).toFixed(1)} h`} label={t('backupHours')} />
              <Metric value={`${c.backup.kwh} kWh`} label={t('backupEnergy')} />
            </View>
          </Section>

          <Section title={t('protectedTitle')}>
            {c.backup.shown.length === 0 ? (
              <Card><T color={colors.sub}>{t('protectedNone')}</T></Card>
            ) : (
              <ListGroup>
                {c.backup.shown.map((p, i) => {
                  const Icon = CATEGORY_ICON[p.category] ?? Users;
                  return (
                    <View key={`${p.category}-${i}`} style={{ flexDirection: 'row', alignItems: 'center', gap: space.m, paddingHorizontal: space.l,
                                                              paddingVertical: space.m, borderTopWidth: i === 0 ? 0 : 1, borderTopColor: colors.border }}>
                      <IconBox icon={Icon} size={36} />
                      <T size={14} weight={600} style={{ flex: 1 }}>{td(`category_${p.category}`, p.category)}</T>
                      <T size={12} mono color={colors.sub}>{t('priority')} {p.priority_class}</T>
                    </View>
                  );
                })}
              </ListGroup>
            )}
            {c.backup.premises_registered > c.backup.shown.length ? (
              <T size={12} color={colors.sub}>
                {fill(t('protectedHidden'), { n: c.backup.premises_registered - c.backup.shown.length })}
              </T>
            ) : null}
          </Section>

          <Section title={t('recentEvents')}>
            {c.recent_events.length === 0 ? (
              <T color={colors.sub}>{t('noEvents')}</T>
            ) : (
              <View style={{ gap: space.m }}>
                {c.recent_events.map((e, i) => {
                  const Icon = EVENT_ICON[e.kind] ?? Activity;
                  return (
                    <View key={`${e.kind}-${e.ts}-${i}`} style={{ flexDirection: 'row', gap: space.m, alignItems: 'flex-start' }}>
                      <View style={{ alignItems: 'center' }}>
                        <IconBox icon={Icon} size={34} />
                      </View>
                      <View style={{ flex: 1 }}>
                        <T size={14} weight={600}>{td(`event_${e.kind}`, e.kind)}</T>
                        <T size={12} color={colors.sub}>{formatIst(e.ts, lang)}</T>
                      </View>
                    </View>
                  );
                })}
              </View>
            )}
            <View style={{ flexDirection: 'row', alignItems: 'center', gap: space.s, marginTop: space.s }}>
              <BatteryCharging size={14} color={colors.sub} />
              <T size={12} color={colors.sub} style={{ flex: 1 }}>{t('communityFootnote')}</T>
            </View>
          </Section>
        </>
      ) : null}
    </Screen>
  );
}

function Metric({ value, label }: { value: string; label: string }) {
  return (
    <Card style={{ flex: 1 }}>
      <T size={19} weight={700} mono>{value}</T>
      <T size={12} color={colors.sub}>{label}</T>
    </Card>
  );
}

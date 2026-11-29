// Backup power, for critical premises: standby or live, the limit, the
// registration, and how the restore works. The replay bar takes the place
// of the design's "simulate a power cut" toggle.
import { router } from 'expo-router';
import { BatteryCharging, CircleCheck, Clock, Gauge, Info, ShieldCheck, Zap } from '@/icons';
import { View } from 'react-native';

import { useApi } from '@/api/client';
import type { Home, Profile } from '@/api/types';
import { Button, Card, IconBox, ListGroup, Notice, Pill, ReplayBar, Screen, Section, Status, T } from '@/components/ui';
import { fill } from '@/i18n';
import { formatIst } from '@/replay';
import { useApp } from '@/state';
import { colors, radius, space, tint } from '@/theme';

function elapsed(since: string, at: string | null): string {
  if (!at) return '–';
  const min = Math.max(0, Math.round((new Date(at).getTime() - new Date(since).getTime()) / 60000));
  return min < 60 ? `${min} min` : `${Math.floor(min / 60)} h ${min % 60} min`;
}

export default function BackupScreen() {
  const { household, t, td, lang, at } = useApp();
  const base = household ? `/api/household/${household.household_id}` : null;
  const home = useApi<Home>(base && `${base}/home`);
  const profile = useApi<Profile>(base && `${base}/profile`, { scoped: false });
  const h = home.data;
  const reg = profile.data?.backup;

  if (profile.data && !reg) {
    return (
      <Screen>
        <Section>
          <Notice icon={Info} tone="neutral"><T size={14}>{t('backupNotRegistered')}</T></Notice>
        </Section>
        <Section><Button label={t('helpTitle')} kind="outline" onPress={() => router.push('/help')} /></Section>
      </Screen>
    );
  }

  const live = h?.grid === 'backup' && h.backup ? h.backup : null;
  const used = live?.current_a != null ? Math.min(100, (live.current_a / live.limit_a) * 100) : null;

  return (
    <Screen onRefresh={() => { home.refresh(); profile.refresh(); }} refreshing={home.loading}>
      <ReplayBar />
      <Status api={home} />

      {h ? (
        <Section>
          {live ? (
            <View style={{ backgroundColor: colors.text, borderRadius: radius.xl, padding: space.l + 4, gap: space.m }}>
              <View style={{ flexDirection: 'row', alignItems: 'center', gap: space.s }}>
                <View style={{ width: 10, height: 10, borderRadius: 5, backgroundColor: colors.danger }} />
                <T size={14} weight={600} color={colors.bg}>{t('gridOffSince')} {formatIst(live.since, lang, false)}</T>
              </View>
              <View style={{ flexDirection: 'row', alignItems: 'center', gap: space.m }}>
                <View style={{ width: 48, height: 48, borderRadius: radius.l, backgroundColor: colors.success, alignItems: 'center', justifyContent: 'center' }}>
                  <ShieldCheck size={24} color={colors.bg} />
                </View>
                <View style={{ flex: 1 }}>
                  <T size={17} weight={700} color={colors.bg}>{t('backupOn')}</T>
                  <T size={12} color={tint(colors.bg, 0.65)}>{fill(t('backupFrom'), { phase: h.phase })}</T>
                </View>
              </View>
              <View style={{ flexDirection: 'row', borderTopWidth: 1, borderTopColor: tint(colors.bg, 0.15), paddingTop: space.m }}>
                <Stat icon={Clock} label={t('elapsed')} value={elapsed(live.since, at)} />
                <Stat icon={BatteryCharging} label={t('batteryWord')} value={h.battery ? `${h.battery.soc_pct}%` : '–'} />
                <Stat icon={Zap} label={t('usedSoFarShort')} value={`${live.drawn_kwh.toFixed(2)} kWh`} />
              </View>
            </View>
          ) : (
            <Card style={{ flexDirection: 'row', alignItems: 'center', gap: space.m }}>
              <IconBox icon={CircleCheck} tone={h.grid === 'on' ? 'success' : 'warning'} size={48} />
              <View style={{ flex: 1 }}>
                <T size={15} weight={700}>{h.grid === 'on' ? t('backupStandby') : t('backupNotStarted')}</T>
                <T size={12} color={colors.sub}>{h.grid === 'on' ? t('backupStandbyBody') : t('backupNotStartedBody')}</T>
              </View>
            </Card>
          )}
        </Section>
      ) : null}

      {live ? (
        <Section title={t('yourBackupLimit')}>
          <Card>
            <View style={{ flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', gap: space.m }}>
              <View style={{ flexDirection: 'row', alignItems: 'center', gap: space.s }}>
                <Gauge size={16} color={colors.primary} />
                <T size={14}>{t('drawingNow')}</T>
              </View>
              <T size={14} weight={700} mono>
                {live.current_a != null ? `${live.current_a} A` : '–'} / {live.limit_a} A
              </T>
            </View>
            <View style={{ height: 12, borderRadius: radius.full, backgroundColor: colors.surface, overflow: 'hidden' }}>
              <View style={{ width: `${used ?? 0}%`, height: '100%', borderRadius: radius.full,
                             backgroundColor: used !== null && used > 85 ? colors.danger : colors.warning }} />
            </View>
            <T size={12} color={colors.sub}>
              {fill(t('limitHint'), { a: live.limit_a, kw: live.limit_kw })}
              {live.current_as_of ? ` ${t('readingAt')} ${formatIst(live.current_as_of, lang, false)}.` : ''}
            </T>
          </Card>
        </Section>
      ) : null}

      {reg ? (
        <Section title={t('backupRegistration')}>
          <ListGroup>
            {([
              [t('category'), <Pill key="c" label={td(`category_${reg.category}`, reg.category)} tone="primary" />],
              [t('priority'), <T key="p" size={14} weight={700} mono>{reg.priority_class}</T>],
              [t('registeredMax'), <T key="m" size={14} weight={700} mono>{reg.max_current_a} A</T>],
            ] as const).map(([k, v], i) => (
              <View key={k} style={{ flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', gap: space.l,
                                     paddingHorizontal: space.l, paddingVertical: space.m, borderTopWidth: i === 0 ? 0 : 1, borderTopColor: colors.border }}>
                <T size={14} color={colors.sub}>{k}</T>
                {v}
              </View>
            ))}
          </ListGroup>
          <T size={12} color={colors.sub}>{t('priorityHint')}</T>
        </Section>
      ) : null}

      <Section title={t('whenPowerBack')}>
        <Card><T size={13} color={colors.sub}>{t('restoreBody')}</T></Card>
      </Section>

      {!live ? (
        <Section>
          <Notice icon={Info} tone="neutral"><T size={12}>{t('backupReplayHint')}</T></Notice>
        </Section>
      ) : null}
    </Screen>
  );
}

function Stat({ icon: Icon, label, value }: { icon: typeof Clock; label: string; value: string }) {
  return (
    <View style={{ flex: 1, gap: 2 }}>
      <View style={{ flexDirection: 'row', alignItems: 'center', gap: 4 }}>
        <Icon size={13} color={tint(colors.bg, 0.6)} />
        <T size={11} color={tint(colors.bg, 0.6)}>{label}</T>
      </View>
      <T size={14} weight={600} mono color={colors.bg}>{value}</T>
    </View>
  );
}

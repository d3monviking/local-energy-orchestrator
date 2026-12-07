// Alerts: the household's message feed, newest first. Opening the screen
// marks the shown alerts read (at the replay moment).
import { router } from 'expo-router';
import {
  BatteryCharging, CalendarClock, CalendarX, ChevronRight, Droplets, Fan, Plug, PlugZap, ShieldCheck, TriangleAlert, Zap, type LucideIcon,
} from '@/icons';
import { useEffect, useRef } from 'react';
import { View } from 'react-native';

import { useAction, useApi } from '@/api/client';
import type { Alert } from '@/api/types';
import { Card, IconBox, Pill, ReplayBar, Screen, Section, Status, T, type Tone } from '@/components/ui';
import { formatIst } from '@/replay';
import { useApp } from '@/state';
import { colors, space } from '@/theme';

const KIND: Record<string, { icon: LucideIcon; tone: Tone }> = {
  load_shedding_notice: { icon: CalendarClock, tone: 'warning' },
  load_shedding_cancelled: { icon: CalendarX, tone: 'neutral' },
  grid_loss: { icon: PlugZap, tone: 'danger' },
  overload_trip: { icon: TriangleAlert, tone: 'danger' },
  grid_return: { icon: Plug, tone: 'success' },
  restore: { icon: Plug, tone: 'success' },
  backup_start: { icon: ShieldCheck, tone: 'solar' },
  island_end: { icon: PlugZap, tone: 'warning' },
  dr_offer: { icon: Zap, tone: 'solar' },
  dr_auto_ac: { icon: Fan, tone: 'primary' },
  dr_auto_shift: { icon: Droplets, tone: 'solar' },
};

/** The offer or event an alert is about, if it has one to open. */
function target(a: Alert): string | null {
  for (const x of a.actions) if ('event_id' in x) return x.event_id;
  return null;
}

export default function AlertsScreen() {
  const { household, t, lang } = useApp();
  const base = household ? `/api/household/${household.household_id}` : null;
  const alerts = useApi<Alert[]>(base && `${base}/alerts`);
  const { send } = useAction();

  // Mark each shown, unread alert read once (not again on refresh).
  const marked = useRef(new Set<number>());
  useEffect(() => {
    if (!base || !alerts.data || alerts.offline) return;
    for (const a of alerts.data) {
      if (!a.read && !marked.current.has(a.id)) {
        marked.current.add(a.id);
        send(`${base}/alerts/${a.id}/read`);
      }
    }
  }, [alerts.data, alerts.offline, base, send]);

  return (
    <Screen onRefresh={alerts.refresh} refreshing={alerts.loading}>
      <Section><T size={13} color={colors.sub}>{t('alertsSub')}</T></Section>
      <ReplayBar />
      <Status api={alerts} />
      {alerts.data && alerts.data.length === 0 ? <Section><T color={colors.sub}>{t('noAlerts')}</T></Section> : null}
      <Section style={{ gap: space.m }}>
        {(alerts.data ?? []).map((a) => {
          const k = KIND[a.kind] ?? { icon: BatteryCharging, tone: 'neutral' as Tone };
          const id = target(a);
          return (
            <Card key={a.id} style={{ flexDirection: 'row', gap: space.m }}
              onPress={id ? () => router.push({ pathname: '/offer/[id]', params: { id } }) : undefined}>
              <IconBox icon={k.icon} tone={k.tone} size={40} />
              <View style={{ flex: 1, gap: 4 }}>
                <T size={14}>{a.body.replace(/^LEO: /, '')}</T>
                <View style={{ flexDirection: 'row', alignItems: 'center', gap: space.s }}>
                  <T size={11} mono color={colors.sub} style={{ flex: 1 }}>{formatIst(a.sent_at, lang)}</T>
                  {!a.read ? <Pill label={t('unread')} tone="primary" /> : null}
                </View>
              </View>
              {id ? <ChevronRight size={18} color={colors.sub} /> : null}
            </Card>
          );
        })}
      </Section>
    </Screen>
  );
}

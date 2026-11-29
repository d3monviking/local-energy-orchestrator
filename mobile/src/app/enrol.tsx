// Join a programme: request a pump smart plug, an AC controller or SMS
// offers. A request is pending until a technician installs the device.
import { CloudOff, Droplets, Fan, Info, MessageSquare, TriangleAlert, type LucideIcon } from '@/icons';
import { View } from 'react-native';

import { useAction, useApi } from '@/api/client';
import type { Enrolment, Programme } from '@/api/types';
import { Button, Card, IconBox, Notice, Pill, Screen, Section, Status, T, type Tone } from '@/components/ui';
import { useApp } from '@/state';
import { colors, space } from '@/theme';

const PROGRAMMES: { key: Programme; icon: LucideIcon; tone: Tone }[] = [
  { key: 'pump_smart_plug', icon: Droplets, tone: 'solar' },
  { key: 'ac_ir_blaster', icon: Fan, tone: 'primary' },
  { key: 'sms_offers', icon: MessageSquare, tone: 'primary' },
];

const STATUS_TONE: Record<Enrolment['status'], Tone> = { requested: 'warning', installed: 'success', cancelled: 'neutral' };

export default function EnrolScreen() {
  const { household, t, td } = useApp();
  const base = household ? `/api/household/${household.household_id}` : null;
  const enrolments = useApi<Enrolment[]>(base && `${base}/enrolments`, { scoped: false });
  const action = useAction();

  async function request(p: Programme) {
    if (!base) return;
    if (await action.send(`${base}/enrol`, { scoped: false, body: { programme: p, channel: 'app' } })) enrolments.refresh();
  }

  return (
    <Screen onRefresh={enrolments.refresh} refreshing={enrolments.loading}>
      <Section>
        <Notice icon={Info}><T size={13} color={colors.onSecondary}>{t('enrolInfo')}</T></Notice>
      </Section>
      {action.error ? (
        <Section>
          <Notice icon={action.offline ? CloudOff : TriangleAlert} tone="warning">
            <T size={13} weight={600} color={colors.warningText}>{action.offline ? t('actionOffline') : action.error}</T>
          </Notice>
        </Section>
      ) : null}
      <Status api={enrolments} />
      <Section style={{ gap: space.m }}>
        {PROGRAMMES.map((p) => {
          // Newest first, so the first match is the current state.
          const latest = enrolments.data?.find((e) => e.programme === p.key);
          const pending = latest && latest.status !== 'cancelled';
          return (
            <Card key={p.key}>
              <View style={{ flexDirection: 'row', gap: space.m, alignItems: 'flex-start' }}>
                <IconBox icon={p.icon} tone={p.tone} />
                <View style={{ flex: 1, gap: 2 }}>
                  <T size={16} weight={700}>{td(`enrol_${p.key}`, p.key)}</T>
                  <T size={13} color={colors.sub}>{td(`enrolBody_${p.key}`, '')}</T>
                  <T size={13} weight={700} color={colors.successText}>{td(`enrolEarn_${p.key}`, '')}</T>
                </View>
              </View>
              {latest ? <Pill label={td(`enrolStatus_${latest.status}`, latest.status)} tone={STATUS_TONE[latest.status]} /> : null}
              {!pending ? (
                <Button label={t('request')} onPress={() => request(p.key)} busy={action.busy}
                  disabled={!enrolments.data || enrolments.offline} />
              ) : null}
            </Card>
          );
        })}
      </Section>
    </Screen>
  );
}

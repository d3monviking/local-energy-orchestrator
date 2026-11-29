// Data and consent: what this household lets LEO do. Current, not replayed.
import { CloudOff, Info, TriangleAlert } from '@/icons';
import { View } from 'react-native';

import { useAction, useApi } from '@/api/client';
import type { Consent } from '@/api/types';
import { Card, Notice, Screen, Section, Status, T, Toggle } from '@/components/ui';
import { formatIst } from '@/replay';
import { useApp } from '@/state';
import { colors, space } from '@/theme';

export default function ConsentsScreen() {
  const { household, t, td, lang } = useApp();
  const base = household ? `/api/household/${household.household_id}` : null;
  const consent = useApi<Consent[]>(base && `${base}/consent`, { scoped: false });
  const action = useAction();

  async function set(c: Consent, granted: boolean) {
    if (!base) return;
    const ok = await action.send(`${base}/consent/${c.purpose}`, { scoped: false, params: { granted: String(granted) } });
    if (ok) consent.refresh();
  }

  return (
    <Screen onRefresh={consent.refresh} refreshing={consent.loading}>
      <Section>
        <Notice icon={Info}><T size={13} color={colors.onSecondary}>{t('consentInfo')}</T></Notice>
      </Section>
      {action.error ? (
        <Section>
          <Notice icon={action.offline ? CloudOff : TriangleAlert} tone="warning">
            <T size={13} weight={600} color={colors.warningText}>{action.offline ? t('actionOffline') : action.error}</T>
          </Notice>
        </Section>
      ) : null}
      <Status api={consent} />
      <Section style={{ gap: space.m }}>
        {(consent.data ?? []).map((c) => (
          <Card key={c.purpose} style={{ flexDirection: 'row', gap: space.m, alignItems: 'flex-start' }}>
            <View style={{ flex: 1, gap: 4 }}>
              <T size={15} weight={700}>{td(`consent_${c.purpose}`, c.purpose)}</T>
              <T size={13} color={colors.sub}>{td(`consentBody_${c.purpose}`, '')}</T>
              <T size={11} mono color={colors.sub}>
                {c.changed_at ? `${t('consentChanged')} ${formatIst(c.changed_at, lang)}` : t('consentNever')}
              </T>
            </View>
            <Toggle value={c.granted} onChange={(v) => set(c, v)} disabled={action.busy || consent.offline}
              label={td(`consent_${c.purpose}`, c.purpose)} />
          </Card>
        ))}
      </Section>
    </Screen>
  );
}

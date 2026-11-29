// Alerts: the household's message feed, newest first.
import { View } from 'react-native';

import { useApi } from '@/api/client';
import type { Alert } from '@/api/types';
import { Card, Pill, ReplayBar, Screen, Status, T } from '@/components/ui';
import { formatIst } from '@/replay';
import { useApp } from '@/state';
import { colors, space } from '@/theme';

export default function AlertsScreen() {
  const { household, t, lang } = useApp();
  const alerts = useApi<Alert[]>(household ? `/api/household/${household.household_id}/alerts` : null);

  return (
    <Screen onRefresh={alerts.refresh} refreshing={alerts.loading}>
      <ReplayBar />
      <Status api={alerts} />
      {alerts.data && alerts.data.length === 0 ? <T color={colors.muted}>{t('noAlerts')}</T> : null}
      {(alerts.data ?? []).map((a) => (
        <Card key={a.id}>
          <View style={{ flexDirection: 'row', alignItems: 'center', gap: space.s }}>
            <T size={13} color={colors.muted} style={{ flex: 1 }}>{formatIst(a.sent_at, lang)}</T>
            {!a.read ? <Pill label={t('unread')} color={colors.info} bg={colors.infoSoft} /> : null}
          </View>
          <T size={16}>{a.body.replace(/^LEO: /, '')}</T>
        </Card>
      ))}
    </Screen>
  );
}

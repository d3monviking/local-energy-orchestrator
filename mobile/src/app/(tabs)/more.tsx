// More: usage, consent, settings, switching household.
import { router } from 'expo-router';

import { Card, Row, Screen, T } from '@/components/ui';
import { useApp } from '@/state';
import { colors } from '@/theme';

export default function MoreScreen() {
  const { household, t, td } = useApp();
  return (
    <Screen>
      {household ? (
        <Card>
          <T size={18} weight="700">{td(`role_${household.role}`, household.role)}</T>
          <T size={14} color={colors.muted}>{household.household_id} · {t('phase')} {household.phase ?? '–'}</T>
        </Card>
      ) : null}
      <Card>
        <Row label={t('usage')} onPress={() => router.push('/usage')} />
        <Row label={t('consent')} onPress={() => router.push('/consent')} />
        <Row label={t('settings')} onPress={() => router.push('/settings')} />
        <Row label={t('switchHousehold')} onPress={() => router.push('/picker')} />
      </Card>
    </Screen>
  );
}

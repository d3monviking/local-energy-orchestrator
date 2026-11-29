// Consent: what this household lets LEO do (read-only until B4).
import { View } from 'react-native';

import { useApi } from '@/api/client';
import type { Consent } from '@/api/types';
import { Card, Pill, Screen, Status, T } from '@/components/ui';
import { useApp } from '@/state';
import { colors, space } from '@/theme';

export default function ConsentScreen() {
  const { household, td } = useApp();
  const consent = useApi<Consent[]>(household ? `/api/household/${household.household_id}/consent` : null, { scoped: false });

  return (
    <Screen onRefresh={consent.refresh} refreshing={consent.loading}>
      <Status api={consent} />
      {(consent.data ?? []).map((c) => (
        <Card key={c.purpose}>
          <View style={{ flexDirection: 'row', alignItems: 'center', gap: space.s }}>
            <T size={16} style={{ flex: 1 }}>{td(`consent_${c.purpose}`, c.purpose)}</T>
            <Pill label={c.granted ? '✓' : '✕'} color={c.granted ? colors.on : colors.muted} bg={c.granted ? colors.onSoft : colors.bg} />
          </View>
        </Card>
      ))}
    </Screen>
  );
}

// My usage: the latest day of meter data (it arrives a day late).
import { View } from 'react-native';

import { useApi } from '@/api/client';
import type { Usage } from '@/api/types';
import { Card, ReplayBar, Screen, Status, T } from '@/components/ui';
import { useApp } from '@/state';
import { colors, space } from '@/theme';

export default function UsageScreen() {
  const { household, t } = useApp();
  const usage = useApi<Usage>(household ? `/api/household/${household.household_id}/usage` : null);
  const u = usage.data;
  const max = u ? Math.max(0.01, ...u.intervals.map((i) => i.import_kwh)) : 1;

  return (
    <Screen onRefresh={usage.refresh} refreshing={usage.loading}>
      <ReplayBar />
      <Status api={usage} />
      {u && !u.date ? <T color={colors.muted}>{t('usageNone')}</T> : null}
      {u && u.date ? (
        <>
          <Card>
            <T size={14} color={colors.muted}>{u.date}</T>
            <T size={28} weight="800">{u.total_import_kwh} kWh</T>
            <T size={15}>{t('similarHomes')}: {u.similar_homes_median_kwh ?? '–'} kWh</T>
            {u.evening_share !== null ? <T size={15}>{t('eveningShare')}: {Math.round(u.evening_share * 100)}%</T> : null}
          </Card>
          <Card>
            {/* 96 quarter-hours as a simple bar strip; a proper chart comes in B4. */}
            <View style={{ flexDirection: 'row', alignItems: 'flex-end', height: 120, gap: 1 }}>
              {u.intervals.map((i) => (
                <View key={i.ts_end} style={{ flex: 1, height: `${(i.import_kwh / max) * 100}%`, backgroundColor: colors.brand, minHeight: 1 }} />
              ))}
            </View>
            <View style={{ flexDirection: 'row', justifyContent: 'space-between', marginTop: space.xs }}>
              <T size={12} color={colors.muted}>5:30 am</T>
              <T size={12} color={colors.muted}>5:30 am</T>
            </View>
          </Card>
        </>
      ) : null}
    </Screen>
  );
}

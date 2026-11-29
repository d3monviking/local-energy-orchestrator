// Earnings: what LEO has paid this household, once settled.
import { View } from 'react-native';

import { useApi } from '@/api/client';
import type { Earnings } from '@/api/types';
import { Card, ReplayBar, rupees, Screen, Status, T } from '@/components/ui';
import { useApp } from '@/state';
import { colors, space } from '@/theme';

export default function EarningsScreen() {
  const { household, t, td } = useApp();
  const earnings = useApi<Earnings>(household ? `/api/household/${household.household_id}/earnings` : null);
  const e = earnings.data;
  const lines: [string, number][] = e
    ? [
        [td('prog_sms_offer', 'sms_offer'), e.by_programme.sms_offer],
        [td('prog_pump_shift', 'pump_shift'), e.by_programme.pump_shift],
        [td('prog_ac_event', 'ac_event'), e.by_programme.ac_event],
        [td('type_absorption_payment', 'absorption_payment'), e.by_type.absorption_payment],
        [td('type_discharge_rebate', 'discharge_rebate'), e.by_type.discharge_rebate],
      ]
    : [];

  return (
    <Screen onRefresh={earnings.refresh} refreshing={earnings.loading}>
      <ReplayBar />
      <Status api={earnings} />
      {e ? (
        <>
          <Card tone={{ bg: colors.brandSoft, border: colors.brand }}>
            <T size={14} color={colors.brand} weight="600">{t('total')}</T>
            <T size={32} weight="800" color={colors.brand}>{rupees(e.total_paise)}</T>
            <T size={14} color={colors.muted}>{t('thisMonth')}: {rupees(e.this_month_paise)}</T>
          </Card>
          {e.total_paise === 0 ? <T color={colors.muted}>{t('noEarnings')}</T> : null}
          <Card>
            {lines.map(([label, paise]) => (
              <View key={label} style={{ flexDirection: 'row', justifyContent: 'space-between', paddingVertical: space.xs }}>
                <T size={15}>{label}</T>
                <T size={15} weight="600">{rupees(paise)}</T>
              </View>
            ))}
          </Card>
          {e.backup_fees_paise !== undefined ? (
            <Card>
              <T size={14} color={colors.muted}>{t('backupFees')}</T>
              <T size={20} weight="700">{rupees(e.backup_fees_paise)}</T>
            </Card>
          ) : null}
        </>
      ) : null}
    </Screen>
  );
}

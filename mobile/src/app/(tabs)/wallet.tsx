// Wallet: what LEO has paid this household, once settled.
import { router } from 'expo-router';
import { BatteryCharging, Droplets, Fan, Info, ShieldCheck, Sun, Zap, type LucideIcon } from '@/icons';
import { View } from 'react-native';

import { useApi } from '@/api/client';
import type { Earnings } from '@/api/types';
import { Card, IconBox, ListGroup, Notice, PageHeader, ReplayBar, rupees, Screen, Section, Status, T, type Tone } from '@/components/ui';
import { formatDay } from '@/replay';
import { useApp } from '@/state';
import { colors, radius, space, tint } from '@/theme';

type Entry = Earnings['entries'][number];

function entryIcon(e: Entry): { icon: LucideIcon; tone: Tone } {
  if (e.type === 'absorption_payment') return { icon: Sun, tone: 'solar' };
  if (e.type === 'discharge_rebate') return { icon: BatteryCharging, tone: 'success' };
  if (e.programme === 'pump_shift') return { icon: Droplets, tone: 'solar' };
  if (e.programme === 'ac_event') return { icon: Fan, tone: 'primary' };
  return { icon: Zap, tone: 'primary' };
}

export default function WalletScreen() {
  const { household, t, td, lang } = useApp();
  const earnings = useApi<Earnings>(household ? `/api/household/${household.household_id}/earnings` : null);
  const e = earnings.data;

  return (
    <Screen safeTop onRefresh={earnings.refresh} refreshing={earnings.loading}>
      <PageHeader title={t('tabWallet')} subtitle={t('walletSub')} />
      <ReplayBar />
      <Status api={earnings} />

      {e ? (
        <>
          <Section>
            <View style={{ backgroundColor: colors.text, borderRadius: radius.xl, padding: space.l + 4, gap: space.xs }}>
              <T size={12} color={tint(colors.bg, 0.6)}>{t('totalEarned')}</T>
              <T size={36} weight={700} mono color={colors.bg}>{rupees(e.total_paise)}</T>
              <T size={12} color={tint(colors.bg, 0.6)}>{t('thisMonth')}: {rupees(e.this_month_paise)}</T>
              <View style={{ flexDirection: 'row', marginTop: space.m, paddingTop: space.m, borderTopWidth: 1, borderTopColor: tint(colors.bg, 0.15) }}>
                <Split label={t('splitOffers')} paise={e.by_type.dr_incentive} />
                <Split label={t('splitSolar')} paise={e.by_type.absorption_payment} />
                <Split label={t('splitBattery')} paise={e.by_type.discharge_rebate} />
              </View>
            </View>
          </Section>

          <Section>
            <Notice icon={Info}><T size={13} color={colors.onSecondary}>{t('walletInfo')}</T></Notice>
          </Section>

          {e.backup_fees_paise !== undefined ? (
            <Section>
              <Card style={{ flexDirection: 'row', gap: space.m, alignItems: 'center' }}>
                <IconBox icon={ShieldCheck} tone="warning" size={40} />
                <View style={{ flex: 1 }}>
                  <T size={14} weight={700}>{t('backupFees')}</T>
                  <T size={12} color={colors.sub}>{t('backupFeesBody')}</T>
                </View>
                <T size={15} weight={700} mono>−{rupees(e.backup_fees_paise)}</T>
              </Card>
            </Section>
          ) : null}

          <Section title={t('statement')}>
            {e.entries.length === 0 ? (
              <T color={colors.sub}>{t('noEarnings')}</T>
            ) : (
              <ListGroup>
                {e.entries.map((x, i) => {
                  const { icon, tone } = entryIcon(x);
                  const label = x.type === 'dr_incentive' && x.programme ? td(`prog_${x.programme}`, x.programme) : td(`type_${x.type}`, x.type);
                  const onPress = x.event_id && x.type === 'dr_incentive' && x.programme === 'sms_offer'
                    ? () => router.push({ pathname: '/offer/[id]', params: { id: x.event_id as string } })
                    : undefined;
                  return (
                    <Row key={`${x.date}-${x.type}-${x.event_id ?? i}`} first={i === 0} icon={icon} tone={tone} label={label}
                      sub={`${formatDay(x.date, lang)}${x.kwh ? ` · ${x.kwh.toFixed(2)} kWh` : ''}`}
                      amount={x.amount_paise} onPress={onPress} />
                  );
                })}
              </ListGroup>
            )}
          </Section>
        </>
      ) : null}
    </Screen>
  );
}

function Split({ label, paise }: { label: string; paise: number }) {
  return (
    <View style={{ flex: 1, alignItems: 'center' }}>
      <T size={14} weight={600} mono color={colors.bg}>{rupees(paise)}</T>
      <T size={11} color={tint(colors.bg, 0.6)}>{label}</T>
    </View>
  );
}

function Row({ first, icon, tone, label, sub, amount, onPress }: {
  first: boolean; icon: LucideIcon; tone: Tone; label: string; sub: string; amount: number; onPress?: () => void;
}) {
  return (
    <Card onPress={onPress} style={{ borderWidth: 0, borderRadius: 0, flexDirection: 'row', alignItems: 'center', gap: space.m,
                                     paddingVertical: space.m, borderTopWidth: first ? 0 : 1, borderTopColor: colors.border }}>
      <IconBox icon={icon} tone={tone} size={38} />
      <View style={{ flex: 1 }}>
        <T size={14} weight={600} lines={1}>{label}</T>
        <T size={12} color={colors.sub}>{sub}</T>
      </View>
      <T size={14} weight={700} mono color={amount > 0 ? colors.successText : colors.sub}>{amount > 0 ? '+' : ''}{rupees(amount)}</T>
    </Card>
  );
}

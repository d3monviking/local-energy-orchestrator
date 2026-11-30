// One statement entry: the amount and what it was worked out from.
import { router, useLocalSearchParams } from 'expo-router';
import { View } from 'react-native';

import { useApi } from '@/api/client';
import type { EarningDetail } from '@/api/types';
import { Button, Card, IconBox, ListGroup, rupees, Screen, Section, Status, T } from '@/components/ui';
import { entryIcon } from '@/earnings';
import { fill } from '@/i18n';
import { formatDay } from '@/replay';
import { useApp } from '@/state';
import { colors, space } from '@/theme';

const PROGRAMME: Record<string, 'sms_offer' | 'ac_event' | 'pump_shift'> = {
  verified_reduction: 'sms_offer', ac_event: 'ac_event', pump_fee: 'pump_shift',
};

export default function EarningScreen() {
  const { id } = useLocalSearchParams<{ id: string }>();
  const { household, t, td, lang } = useApp();
  const api = useApi<EarningDetail>(household ? `/api/household/${household.household_id}/earnings/${id}` : null);
  const d = api.data;
  if (!d) return <Screen><Status api={api} /></Screen>;

  const programme = d.type === 'dr_incentive' ? PROGRAMME[d.basis] ?? null : null;
  const { icon, tone } = entryIcon({ type: d.type, programme });
  const label = programme ? td(`prog_${programme}`, programme) : td(`type_${d.type}`, d.type);
  const fee = d.type === 'backup_fee';
  const kwh = (d.matched_kwh ?? d.deficit_kwh)?.toFixed(2) ?? '–';
  const pct = Math.round(d.scaling_factor * 100);
  let why = fill(td(`why_${d.basis}`, ''), {
    kwh, level: d.offer?.level_rs ?? '–', rank: d.rank ?? '–', of: d.ranked_of ?? '–',
    pool: d.battery_discharge_kwh != null ? Math.round(d.battery_discharge_kwh) : '–',
  });
  if ((d.type === 'absorption_payment' || d.type === 'discharge_rebate') && d.scaling_factor < 1) {
    why += ` ${fill(t('whyScaled'), { pct })}`;
  }

  const rows: [string, string, boolean?][] = [[t('date'), formatDay(d.date, lang)]];
  if (d.matched_kwh !== null || d.deficit_kwh !== null) rows.push([t('energy'), `${kwh} kWh`]);
  if (d.type === 'absorption_payment') rows.push([t('paidSlots'), fill(t('paidSlotsValue'), { n: d.slots })]);
  if (d.battery_discharge_kwh != null) rows.push([t('batteryGaveBack'), `${d.battery_discharge_kwh} kWh`]);
  if (d.rank !== null) rows.push([t('rankLabel'), `${d.rank} / ${d.ranked_of ?? '–'}`]);
  if (d.type === 'absorption_payment' || d.type === 'discharge_rebate') {
    rows.push([t('scaling'), `${pct}%`], [t('budget'), rupees(d.period_budget_paise)]);
  }
  rows.push([t('source'), t('sourceValue')], [t('entryId'), `STL-${d.id}`, true]);

  return (
    <Screen onRefresh={api.refresh} refreshing={api.loading}>
      <Section>
        <Card style={{ alignItems: 'center', paddingVertical: space.xl }}>
          <IconBox icon={icon} tone={tone} size={56} />
          <T size={12} weight={600} color={colors.sub}>{formatDay(d.date, lang)}</T>
          <T size={18} weight={700} style={{ textAlign: 'center' }}>{label}</T>
          <T size={36} weight={700} mono color={fee ? colors.text : d.amount_paise > 0 ? colors.successText : colors.sub}>
            {fee ? '−' : d.amount_paise > 0 ? '+' : ''}{rupees(d.amount_paise)}
          </T>
        </Card>
      </Section>

      {why.trim() ? (
        <Section title={t('whyAmount')}><Card><T size={14}>{why}</T></Card></Section>
      ) : null}

      <Section title={t('details')}>
        <ListGroup>
          {rows.map(([k, v, mono], i) => (
            <View key={k} style={{ flexDirection: 'row', justifyContent: 'space-between', gap: space.l, paddingHorizontal: space.l,
                                   paddingVertical: space.m, borderTopWidth: i === 0 ? 0 : 1, borderTopColor: colors.border }}>
              <T size={14} color={colors.sub}>{k}</T>
              <T size={mono ? 12 : 14} weight={600} mono={mono} style={{ flexShrink: 1, textAlign: 'right' }}>{v}</T>
            </View>
          ))}
        </ListGroup>
      </Section>

      {d.offer ? (
        <Section>
          <Button label={t('viewOffer')} kind="outline"
            onPress={() => router.push({ pathname: '/offer/[id]', params: { id: d.offer!.event_id } })} />
        </Section>
      ) : null}
    </Screen>
  );
}

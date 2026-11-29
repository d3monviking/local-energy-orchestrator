// Offers: power-saving requests and the automated events this home is in.
import { router, useFocusEffect } from 'expo-router';
import { Info } from '@/icons';
import { useCallback, useRef, useState } from 'react';
import { View } from 'react-native';

import { useApi } from '@/api/client';
import type { Offer } from '@/api/types';
import { Card, IconBox, Notice, PageHeader, Pill, ReplayBar, rupees, Screen, Section, Segmented, Status, T } from '@/components/ui';
import { isOpen, offerAmountPaise, offerIcon, offerStatus, offerTitleKey } from '@/offers';
import { formatIst } from '@/replay';
import { useApp } from '@/state';
import { colors, space } from '@/theme';

export default function OffersScreen() {
  const { household, t } = useApp();
  const offers = useApi<Offer[]>(household ? `/api/household/${household.household_id}/offers` : null);
  const [tab, setTab] = useState<'open' | 'past'>('open');

  // A reply on the detail screen changes the list: refresh on return.
  const first = useRef(true);
  const { refresh } = offers;
  useFocusEffect(useCallback(() => {
    if (first.current) { first.current = false; return; }
    refresh();
  }, [refresh]));

  const all = offers.data ?? [];
  const list = all.filter((o) => (tab === 'open' ? isOpen(o) : !isOpen(o)));
  const sms = all.filter((o) => o.kind === 'sms_offer');
  const replied = sms.filter((o) => o.status === 'accepted' || o.status === 'declined').length;
  const paid = all.reduce((s, o) => s + (o.kind === 'sms_offer' ? o.paid_paise ?? 0 : o.status === 'completed' ? Math.round(o.level_rs * 100) : 0), 0);
  const saved = sms.reduce((s, o) => s + (o.verified_kwh ?? 0), 0);

  return (
    <Screen safeTop onRefresh={offers.refresh} refreshing={offers.loading}>
      <PageHeader title={t('tabOffers')} subtitle={t('offersSub')} />
      <ReplayBar />
      <Section>
        <Segmented options={[{ key: 'open', label: t('segOpen') }, { key: 'past', label: t('segPast') }]} value={tab} onChange={setTab} />
      </Section>
      <Status api={offers} />

      {tab === 'past' && offers.data ? (
        <Section>
          <View style={{ flexDirection: 'row', gap: space.s }}>
            <Stat label={t('statResponded')} value={`${replied} / ${sms.length}`} />
            <Stat label={t('statPaid')} value={rupees(paid)} />
            <Stat label={t('statSaved')} value={`${saved.toFixed(1)} kWh`} />
          </View>
        </Section>
      ) : null}

      {offers.data && list.length === 0 ? (
        <Section><T color={colors.sub}>{tab === 'open' ? t('noOpen') : t('noPast')}</T></Section>
      ) : null}

      <Section style={{ gap: space.m }}>
        {list.map((o) => <OfferCard key={`${o.kind}-${o.event_id}`} offer={o} />)}
      </Section>

      <Section>
        <Notice icon={Info}><T size={13} color={colors.onSecondary}>{t('payInfo')}</T></Notice>
      </Section>
    </Screen>
  );
}

function OfferCard({ offer: o }: { offer: Offer }) {
  const { t, lang } = useApp();
  const { icon, tone } = offerIcon(o);
  const status = offerStatus(o);
  const amount = offerAmountPaise(o);
  return (
    <Card onPress={() => router.push({ pathname: '/offer/[id]', params: { id: o.event_id } })}
      style={{ flexDirection: 'row', gap: space.m }}>
      <IconBox icon={icon} tone={tone} />
      <View style={{ flex: 1, gap: 2 }}>
        <View style={{ flexDirection: 'row', gap: space.s, alignItems: 'flex-start' }}>
          <T size={15} weight={700} style={{ flex: 1 }}>{t(offerTitleKey(o))}</T>
          <T size={14} weight={700} mono>{amount === null ? '—' : rupees(amount)}</T>
        </View>
        <T size={12} color={colors.sub}>{formatIst(o.window_start, lang)} – {formatIst(o.window_end, lang, false)}</T>
        <View style={{ flexDirection: 'row', alignItems: 'center', gap: space.s, marginTop: space.xs }}>
          <Pill label={t(status.key)} tone={status.tone} />
          {o.status === 'open' ? <T size={11} color={colors.sub}>{t('replyBy')} {formatIst(o.window_start, lang, false)}</T> : null}
        </View>
      </View>
    </Card>
  );
}

function Stat({ label, value }: { label: string; value: string }) {
  return (
    <Card style={{ flex: 1, alignItems: 'center', paddingVertical: space.m, paddingHorizontal: space.xs, gap: 0 }}>
      <T size={15} weight={700} mono>{value}</T>
      <T size={11} color={colors.sub}>{label}</T>
    </Card>
  );
}

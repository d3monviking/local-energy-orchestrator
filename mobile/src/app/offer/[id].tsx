// One offer or automated event: what it is, and the action it allows.
// SMS offers: accept / decline (once, before the window starts).
// Automated AC / pump events: one-tap opt-out until the event ends.
import { useLocalSearchParams } from 'expo-router';
import { CircleCheck, CloudOff, MessageSquare, TriangleAlert, Zap } from '@/icons';
import { Alert as Confirm, View } from 'react-native';

import { useAction, useApi } from '@/api/client';
import type { Offer } from '@/api/types';
import { Button, Card, Fact, IconBox, Notice, Pill, ReplayBar, rupees, Screen, Section, Status, T } from '@/components/ui';
import type { StringKey } from '@/i18n';
import { isAppeal, offerIcon, offerStatus, offerTitleKey } from '@/offers';
import { formatIst } from '@/replay';
import { useApp } from '@/state';
import { colors, radius, space, tint } from '@/theme';

const STEPS: Record<'sms' | 'ac' | 'pump', StringKey[]> = {
  sms: ['steps_sms_1', 'steps_sms_2', 'steps_sms_3'],
  ac: ['steps_ac_1', 'steps_ac_2', 'steps_ac_3'],
  pump: ['steps_pump_1', 'steps_pump_2', 'steps_pump_3'],
};

export default function OfferDetail() {
  const { id } = useLocalSearchParams<{ id: string }>();
  const { household, t, lang } = useApp();
  const base = household ? `/api/household/${household.household_id}` : null;
  const offers = useApi<Offer[]>(base && `${base}/offers`);
  const action = useAction();
  const o = offers.data?.find((x) => x.event_id === id) ?? null;

  async function reply(accept: boolean) {
    if (!base || !o) return;
    if (await action.send(`${base}/offers/${o.event_id}/reply`, { body: { accept } })) offers.refresh();
  }
  function optOut() {
    if (!base || !o) return;
    Confirm.alert(t('optOut'), t('optOutConfirm'), [
      { text: t('cancel'), style: 'cancel' },
      { text: t('optOut'), style: 'destructive', onPress: async () => {
        if (await action.send(`${base}/events/${o.event_id}/override`)) offers.refresh();
      } },
    ]);
  }

  if (!o) {
    return (
      <Screen onRefresh={offers.refresh} refreshing={offers.loading}>
        <ReplayBar />
        <Status api={offers} />
        {offers.data ? <Section><T color={colors.sub}>{t('notFound')}</T></Section> : null}
      </Screen>
    );
  }

  const { icon, tone } = offerIcon(o);
  const status = offerStatus(o);
  const appeal = isAppeal(o);
  const steps = o.kind === 'sms_offer' ? STEPS.sms : o.kind === 'ac_event' ? STEPS.ac : STEPS.pump;
  const explain: StringKey = o.kind === 'sms_offer' ? (appeal ? 'explain_appeal' : 'explain_sms_offer') : o.kind === 'ac_event' ? 'explain_ac_event' : 'explain_pump_shift';
  const paidValue = o.kind === 'sms_offer' && o.paid_paise !== null ? rupees(o.paid_paise) : null;
  const ahead = o.status === 'open' || o.status === 'scheduled' || o.status === 'active';

  return (
    <Screen onRefresh={offers.refresh} refreshing={offers.loading}>
      <ReplayBar />
      <Status api={offers} />

      <Section>
        <View style={{ backgroundColor: colors.accent, borderRadius: radius.xl, padding: space.l + 4, gap: space.m }}>
          <View style={{ flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between' }}>
            <IconBox icon={icon} tone={tone} size={48} />
            <Pill label={t(status.key)} tone={status.tone} />
          </View>
          <T size={22} weight={800}>{t(offerTitleKey(o))}</T>
          <T size={14} color={tint(colors.text, 0.8)}>{t(explain)}</T>
          <View style={{ flexDirection: 'row', gap: space.s }}>
            <Fact label={t('when')} value={`${formatIst(o.window_start, lang, false)} – ${formatIst(o.window_end, lang, false)}`} />
            <Fact label={paidValue ? t('paid') : t('payment')}
              value={paidValue ?? (appeal ? t('appeal') : rupees(Math.round(o.level_rs * 100)))} />
            {o.kind === 'sms_offer' && o.status === 'open'
              ? <Fact label={t('replyBy')} value={formatIst(o.window_start, lang, false)} />
              : null}
          </View>
        </View>
      </Section>

      {action.error ? (
        <Section>
          <Notice icon={action.offline ? CloudOff : TriangleAlert} tone="warning">
            <T size={13} weight={600} color={colors.warningText}>{action.offline ? t('actionOffline') : action.error}</T>
          </Notice>
        </Section>
      ) : null}

      <Section>
        {o.kind === 'sms_offer' ? (
          o.status === 'open' ? (
            <View style={{ gap: space.s }}>
              <Button label={t('yesDo')} onPress={() => reply(true)} busy={action.busy} />
              <Button label={t('notThisTime')} kind="outline" onPress={() => reply(false)} disabled={action.busy} />
            </View>
          ) : o.status === 'accepted' ? (
            <ResultCard ok title={t('acceptedTitle')} body={t('acceptedBody')} />
          ) : o.status === 'declined' ? (
            <ResultCard title={t('declinedTitle')} body={t('declinedBody')} />
          ) : (
            <ResultCard body={t('expiredBody')} />
          )
        ) : o.status === 'overridden' ? (
          <ResultCard title={t('overriddenTitle')} body={t('overriddenBody')} />
        ) : o.status === 'completed' ? (
          <ResultCard ok body={t('completedBody')} />
        ) : (
          <Card>
            <T size={15} weight={700}>{t('autoTitle')}</T>
            <T size={13} color={colors.sub}>{t('autoBody')}</T>
            {o.can_override ? <Button label={t('optOut')} kind="danger" onPress={optOut} busy={action.busy} /> : null}
          </Card>
        )}
      </Section>

      {o.kind === 'sms_offer' && o.status === 'accepted' && !appeal ? (
        <Section title={t('result')}>
          <Card style={{ flexDirection: 'row', alignItems: 'center', gap: space.m }}>
            <Zap size={18} color={colors.primary} />
            <T size={14} style={{ flex: 1 }}>{t('verifiedKwh')}</T>
            <T size={15} weight={700} mono>{o.verified_kwh !== null ? `${o.verified_kwh.toFixed(2)} kWh` : t('notSettled')}</T>
          </Card>
        </Section>
      ) : null}

      {ahead ? (
        <>
          <Section title={t('whatToDo')}>
            <Card style={{ padding: 0, gap: 0 }}>
              {steps.map((k, i) => (
                <View key={k} style={{ flexDirection: 'row', gap: space.m, padding: space.l,
                                       borderTopWidth: i ? 1 : 0, borderTopColor: colors.border }}>
                  <View style={{ width: 24, height: 24, borderRadius: 12, backgroundColor: colors.secondary, alignItems: 'center', justifyContent: 'center' }}>
                    <T size={12} weight={700} mono color={colors.onSecondary}>{i + 1}</T>
                  </View>
                  <T size={14} style={{ flex: 1 }}>{t(k)}</T>
                </View>
              ))}
            </Card>
          </Section>
          <Section title={t('withoutApp')}>
            <Card style={{ flexDirection: 'row', alignItems: 'center', gap: space.m }}>
              <MessageSquare size={20} color={colors.primary} />
              <T size={14} style={{ flex: 1 }}>{o.kind === 'sms_offer' ? t('smsReplyOffer') : t('smsReplyAuto')}</T>
            </Card>
          </Section>
        </>
      ) : null}
    </Screen>
  );
}

function ResultCard({ ok, title, body }: { ok?: boolean; title?: string; body: string }) {
  return (
    <Card style={ok ? { borderColor: tint(colors.success, 0.4), backgroundColor: tint(colors.success, 0.1) } : undefined}>
      <View style={{ flexDirection: 'row', gap: space.m }}>
        {ok ? <CircleCheck size={22} color={colors.success} /> : null}
        <View style={{ flex: 1, gap: 2 }}>
          {title ? <T size={15} weight={700}>{title}</T> : null}
          <T size={13} color={colors.sub}>{body}</T>
        </View>
      </View>
    </Card>
  );
}

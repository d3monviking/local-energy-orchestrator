// Home: is the power on, what's happening tonight, what to do.
import { router, useFocusEffect } from 'expo-router';
import { Bell, CalendarClock, CalendarX, ChevronRight, CircleHelp, ClipboardList, History, Lightbulb, ShieldCheck, Zap, type LucideIcon } from '@/icons';
import { useCallback, useRef } from 'react';
import { Pressable, View } from 'react-native';

import { useApi } from '@/api/client';
import type { Alert, Earnings, Home, Offer, Usage } from '@/api/types';
import { BatteryCard, ForecastStrip } from '@/components/energy';
import { Card, IconBox, Notice, Pill, ReplayBar, rupees, Screen, Section, Status, T } from '@/components/ui';
import { isOpen, offerAmountPaise, offerIcon, offerStatus, offerTitleKey } from '@/offers';
import { formatIst } from '@/replay';
import { ROLE_ICON } from '@/roles';
import { useApp } from '@/state';
import { colors, radius, space, tint } from '@/theme';

function greetingKey(at: string | null): 'goodMorning' | 'goodAfternoon' | 'goodEvening' {
  const istHour = (new Date(at ?? Date.now()).getUTCHours() + 5.5) % 24;
  return istHour < 12 ? 'goodMorning' : istHour < 17 ? 'goodAfternoon' : 'goodEvening';
}

export default function HomeScreen() {
  const { household, t, td, lang, at } = useApp();
  const base = household ? `/api/household/${household.household_id}` : null;
  const home = useApi<Home>(base && `${base}/home`);
  const alerts = useApi<Alert[]>(base && `${base}/alerts`);
  const offers = useApi<Offer[]>(base && `${base}/offers`);
  const earnings = useApi<Earnings>(base && `${base}/earnings`);
  const usage = useApi<Usage>(base && `${base}/usage`);

  // Coming back from Alerts (which marks them read) or an offer: refresh.
  const first = useRef(true);
  const { refresh: refreshAlerts } = alerts;
  const { refresh: refreshOffers } = offers;
  useFocusEffect(useCallback(() => {
    if (first.current) { first.current = false; return; }
    refreshAlerts();
    refreshOffers();
  }, [refreshAlerts, refreshOffers]));

  const refreshAll = () => [home, alerts, offers, earnings, usage].forEach((a) => a.refresh());
  const h = home.data;
  const unread = (alerts.data ?? []).filter((a) => !a.read).length;
  const list = offers.data ?? [];
  const current = list.find((o) => o.event_id === h?.next_action?.id && isOpen(o)) ?? list.find(isOpen) ?? null;
  const RoleIcon = household ? ROLE_ICON[household.role] : Zap;

  return (
    <Screen safeTop onRefresh={refreshAll} refreshing={home.loading}>
      {/* Header: who, greeting, alerts bell */}
      <View style={{ flexDirection: 'row', alignItems: 'center', gap: space.m, paddingHorizontal: space.l }}>
        <Pressable accessibilityRole="button" accessibilityLabel={t('tabProfile')} onPress={() => router.push('/profile')}
          style={{ width: 44, height: 44, borderRadius: radius.full, backgroundColor: colors.primary, alignItems: 'center', justifyContent: 'center' }}>
          <RoleIcon size={20} color={colors.onPrimary} />
        </Pressable>
        <View style={{ flex: 1 }}>
          <T size={12} color={colors.sub}>{t(greetingKey(at))}</T>
          <T size={15} weight={700} lines={1}>
            {household ? `${td(`role_${household.role}`, household.role)} · ${household.household_id}` : ''}
          </T>
        </View>
        <Pressable accessibilityRole="button" accessibilityLabel={`${t('alertsTitle')}, ${unread} ${t('unread')}`}
          onPress={() => router.push('/alerts')}
          style={{ width: 44, height: 44, borderRadius: radius.full, borderWidth: 1, borderColor: colors.border, backgroundColor: colors.card,
                   alignItems: 'center', justifyContent: 'center' }}>
          <Bell size={20} color={colors.text} />
          {unread > 0 ? (
            <View style={{ position: 'absolute', top: 4, right: 4, minWidth: 18, height: 18, borderRadius: 9, backgroundColor: colors.danger,
                           alignItems: 'center', justifyContent: 'center', paddingHorizontal: 4 }}>
              <T size={10} weight={700} color="#FFFFFF">{unread}</T>
            </View>
          ) : null}
        </Pressable>
      </View>

      <ReplayBar />
      <Status api={home} />

      {h ? (
        <>
          <Section><GridCard home={h} /></Section>

          {h.scheduled_cut && h.grid === 'on' ? (
            <Section>
              {h.scheduled_cut.cancelled_at ? (
                <Notice icon={CalendarX} tone="neutral">
                  <T size={14} weight={700}>
                    {t('cutCancelledTitle')} · {formatIst(h.scheduled_cut.start, lang, false)} – {formatIst(h.scheduled_cut.end, lang, false)}
                  </T>
                  <T size={13}>{t('cutCancelledBody')}</T>
                </Notice>
              ) : (
                <Notice icon={CalendarClock} tone="warning">
                  <T size={14} weight={700} color={colors.warningText}>
                    {t('scheduledCutTitle')} · {formatIst(h.scheduled_cut.start, lang, false)} – {formatIst(h.scheduled_cut.end, lang, false)}
                  </T>
                  <T size={13}>{t('scheduledCutBody')}</T>
                </Notice>
              )}
            </Section>
          ) : null}

          {h.tonight ? (
            <Section title={t('tonightTitle')}
              action={<Pill label={td(`stress_${h.tonight.stress}`, h.tonight.stress)}
                tone={h.tonight.stress === 'high' ? 'danger' : h.tonight.stress === 'medium' ? 'warning' : 'success'} />}>
              <Card>
                <View style={{ flexDirection: 'row', alignItems: 'flex-start', gap: space.m }}>
                  <View style={{ flex: 1 }}>
                    <T size={13} color={colors.sub}>{t('busyHours')}</T>
                    <T size={20} weight={800}>
                      {formatIst(h.tonight.peak_start, lang, false)} – {formatIst(h.tonight.peak_end, lang, false)}
                    </T>
                  </View>
                  <IconBox icon={Zap} tone={h.tonight.stress === 'high' ? 'danger' : 'warning'} size={40} />
                </View>
                <ForecastStrip hourly={h.tonight.hourly} at={at} />
                <View style={{ flexDirection: 'row', alignItems: 'center', gap: space.s, borderTopWidth: 1, borderTopColor: colors.border,
                               paddingTop: space.s, marginTop: space.xs }}>
                  <T size={13} color={colors.sub} style={{ flex: 1 }}>{td(`stressHint_${h.tonight.stress}`, '')}</T>
                  <Pill label={t(`confidence_${h.tonight.confidence}`)} tone="neutral" />
                </View>
              </Card>
            </Section>
          ) : null}

          {h.battery ? (
            <Section><BatteryCard battery={h.battery} title={`${t('communityBattery')} · ${t('yourPhaseBattery')} ${h.battery.phase}`} /></Section>
          ) : null}

          {current ? (
            <Section title={t('yourOffer')}
              action={<Pressable onPress={() => router.navigate('/offers')} hitSlop={8}><T size={13} weight={700} color={colors.primary}>{t('seeAll')}</T></Pressable>}>
              <OfferSummary offer={current} />
            </Section>
          ) : null}

          <Section>
            <View style={{ flexDirection: 'row', gap: space.m }}>
              <Card style={{ flex: 1 }} onPress={() => router.navigate('/wallet')}>
                <T size={12} color={colors.sub}>{t('earnedThisMonth')}</T>
                <T size={22} weight={700} mono>{earnings.data ? rupees(earnings.data.this_month_paise) : '–'}</T>
                <T size={11} color={colors.sub}>{t('lifetime')} {earnings.data ? rupees(earnings.data.total_paise) : '–'}</T>
              </Card>
              <Card style={{ flex: 1 }} onPress={() => router.navigate('/usage')}>
                <T size={12} color={colors.sub}>{t('latestUsage')}</T>
                <T size={22} weight={700} mono>{usage.data?.total_import_kwh != null ? `${usage.data.total_import_kwh.toFixed(1)}` : '–'}
                  <T size={13} color={colors.sub}> kWh</T></T>
                <T size={11} color={colors.sub}>{usage.data?.date ?? t('noData')}</T>
              </Card>
            </View>
          </Section>

          <Section title={t('quickActions')}>
            <View style={{ flexDirection: 'row', gap: space.s }}>
              {h.is_backup_premise ? (
                <QuickAction icon={ShieldCheck} label={t('qaBackup')} onPress={() => router.push('/backup')} />
              ) : (
                <QuickAction icon={Bell} label={t('qaAlerts')} onPress={() => router.push('/alerts')} />
              )}
              <QuickAction icon={ClipboardList} label={t('qaJoin')} onPress={() => router.push('/enrol')} />
              <QuickAction icon={CircleHelp} label={t('qaHelp')} onPress={() => router.push('/help')} />
              <QuickAction icon={History} label={t('qaReplay')} onPress={() => router.push('/settings')} />
            </View>
          </Section>

          <Section>
            <Notice icon={Lightbulb} tone="neutral">
              <T size={12} weight={700} color={colors.sub}>{t('tip').toUpperCase()}</T>
              <T size={14}>{h.tip}</T>
            </Notice>
          </Section>
        </>
      ) : null}
    </Screen>
  );
}

/** Power on (green), power cut (dark), or on LEO backup (dark with the limit). */
function GridCard({ home: h }: { home: Home }) {
  const { t, lang } = useApp();
  if (h.grid === 'on') {
    return (
      <View style={{ backgroundColor: colors.primary, borderRadius: radius.l + 4, padding: space.l, gap: space.m }}>
        <View style={{ flexDirection: 'row', alignItems: 'center', gap: space.s }}>
          <View style={{ width: 10, height: 10, borderRadius: 5, backgroundColor: colors.success, borderWidth: 2, borderColor: tint(colors.onPrimary, 0.5) }} />
          <T size={15} weight={700} color={colors.onPrimary}>{t('gridOn')}</T>
        </View>
        <View>
          <T size={30} weight={700} mono color={colors.onPrimary}>{h.phase}</T>
          <T size={12} color={tint(colors.onPrimary, 0.75)}>{t('yourPhase')}</T>
        </View>
      </View>
    );
  }
  const backup = h.grid === 'backup' ? h.backup : null;
  return (
    <View style={{ backgroundColor: colors.text, borderRadius: radius.l + 4, padding: space.l, gap: space.s }}>
      <View style={{ flexDirection: 'row', alignItems: 'center', gap: space.s }}>
        <View style={{ width: 10, height: 10, borderRadius: 5, backgroundColor: backup ? colors.solar : colors.danger }} />
        <T size={15} weight={700} color={colors.bg} style={{ flex: 1 }}>{backup ? t('gridBackup') : t('gridOutage')}</T>
        {h.outage ? <Pill label={h.outage.planned ? t('planned') : t('unplanned')} tone={h.outage.planned ? 'solar' : 'danger'} /> : null}
      </View>
      {h.outage ? (
        <T size={13} color={tint(colors.bg, 0.75)}>
          {t('since')} {formatIst(h.outage.since, lang, false)}
          {h.outage.expected_end ? ` · ${t('expectedBack')} ${formatIst(h.outage.expected_end, lang, false)}` : ''}
        </T>
      ) : null}
      {backup ? (
        <>
          <View style={{ flexDirection: 'row', alignItems: 'center', gap: space.s, marginTop: space.xs }}>
            <ShieldCheck size={18} color={colors.solar} />
            <T size={13} weight={600} color={colors.solar}>{t('backupLimit')}</T>
          </View>
          <View style={{ flexDirection: 'row', alignItems: 'flex-end', gap: space.l }}>
            <T size={30} weight={700} mono color={colors.bg}>{backup.limit_a} A</T>
            <T size={14} mono color={tint(colors.bg, 0.75)} style={{ marginBottom: 5 }}>{backup.limit_kw} kW</T>
            <T size={13} color={tint(colors.bg, 0.75)} style={{ marginBottom: 5, flex: 1, textAlign: 'right' }}>
              {backup.drawn_kwh.toFixed(2)} kWh {t('usedSoFar')}
            </T>
          </View>
          <T size={12} color={tint(colors.bg, 0.65)}>{t('backupHint')}</T>
        </>
      ) : (
        <T size={12} color={tint(colors.bg, 0.65)}>{t('outageHint')}</T>
      )}
    </View>
  );
}

function OfferSummary({ offer }: { offer: Offer }) {
  const { t, lang } = useApp();
  const { icon, tone } = offerIcon(offer);
  const status = offerStatus(offer);
  const amount = offerAmountPaise(offer);
  return (
    <Card onPress={() => router.push({ pathname: '/offer/[id]', params: { id: offer.event_id } })}
      style={{ backgroundColor: colors.accent }}>
      <View style={{ flexDirection: 'row', gap: space.m, alignItems: 'flex-start' }}>
        <IconBox icon={icon} tone={tone} />
        <View style={{ flex: 1 }}>
          <T size={15} weight={700}>{t(offerTitleKey(offer))}</T>
          <T size={12} color={colors.sub}>
            {formatIst(offer.window_start, lang, false)} – {formatIst(offer.window_end, lang, false)}
          </T>
        </View>
        <View style={{ alignItems: 'flex-end' }}>
          <T size={11} color={colors.sub}>{amount === null ? '' : t('earnAbout')}</T>
          <T size={18} weight={700} mono color={colors.onAccent}>{amount === null ? t('appeal') : rupees(amount)}</T>
        </View>
      </View>
      <View style={{ flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', borderTopWidth: 1,
                     borderTopColor: tint(colors.text, 0.1), paddingTop: space.s, marginTop: space.xs }}>
        <Pill label={t(status.key)} tone={status.tone} />
        <View style={{ flexDirection: 'row', alignItems: 'center', gap: 2 }}>
          <T size={13} weight={700} color={colors.primary}>{t('open')}</T>
          <ChevronRight size={15} color={colors.primary} />
        </View>
      </View>
    </Card>
  );
}

function QuickAction({ icon, label, onPress }: { icon: LucideIcon; label: string; onPress: () => void }) {
  return (
    <Card onPress={onPress} label={label} style={{ flex: 1, alignItems: 'center', paddingHorizontal: space.xs, paddingVertical: space.m }}>
      <IconBox icon={icon} size={40} />
      <T size={11} weight={600} style={{ textAlign: 'center' }} lines={2}>{label}</T>
    </Card>
  );
}

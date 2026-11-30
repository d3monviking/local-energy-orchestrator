// Help: SMS replies, what the alerts mean, common questions. No phone
// numbers: the prototype has no real coordinator or helpline to show.
import { useState } from 'react';
import { Pressable, View } from 'react-native';

import { Bell, CalendarClock, ChevronRight, Fan, Gift, MessageSquare, PowerOff, ShieldCheck, Wallet, type LucideIcon } from '@/icons';
import { Card, IconBox, ListGroup, Section, Screen, T } from '@/components/ui';
import type { StringKey } from '@/i18n';
import { useApp } from '@/state';
import { colors, space } from '@/theme';

const SMS: [string, StringKey][] = [['YES · ಹೌದು', 'smsYes'], ['NO · ಇಲ್ಲ', 'smsNo'], ['STOP · ನಿಲ್ಲಿಸಿ', 'smsStop']];

const ALERTS: [LucideIcon, StringKey, StringKey][] = [
  [Gift, 'alertOfferTitle', 'alertOfferBody'],
  [Fan, 'alertAutoTitle', 'alertAutoBody'],
  [CalendarClock, 'scheduledCutTitle', 'alertCutBody'],
  [PowerOff, 'gridOutage', 'alertOutageBody'],
  [ShieldCheck, 'gridBackup', 'alertBackupBody'],
  [Wallet, 'alertPaidTitle', 'alertPaidBody'],
];

const FAQ: [StringKey, StringKey][] = [
  ['faqPenaltyQ', 'faqPenaltyA'], ['faqMeasureQ', 'faqMeasureA'], ['faqWhenPaidQ', 'faqWhenPaidA'], ['faqPoolQ', 'faqPoolA'],
  ['faqZeroQ', 'faqZeroA'], ['faqCutQ', 'faqCutA'], ['faqDataQ', 'faqDataA'],
];

export default function HelpScreen() {
  const { t } = useApp();
  return (
    <Screen>
      <Section title={t('smsCommands')}>
        <T size={13} color={colors.sub}>{t('smsCommandsHint')}</T>
        <ListGroup>
          {SMS.map(([cmd, key], i) => (
            <View key={cmd} style={{ flexDirection: 'row', alignItems: 'center', gap: space.m, paddingHorizontal: space.l, paddingVertical: space.m,
                                     borderTopWidth: i === 0 ? 0 : 1, borderTopColor: colors.border }}>
              <MessageSquare size={16} color={colors.primary} />
              <T size={13} weight={700} mono style={{ width: 128 }}>{cmd}</T>
              <T size={13} color={colors.sub} style={{ flex: 1 }}>{t(key)}</T>
            </View>
          ))}
        </ListGroup>
      </Section>

      <Section title={t('whatAlertsMean')}>
        <ListGroup>
          {ALERTS.map(([icon, title, body], i) => (
            <View key={title} style={{ flexDirection: 'row', gap: space.m, paddingHorizontal: space.l, paddingVertical: space.m,
                                       borderTopWidth: i === 0 ? 0 : 1, borderTopColor: colors.border }}>
              <IconBox icon={icon} size={36} />
              <View style={{ flex: 1 }}>
                <T size={14} weight={700}>{t(title)}</T>
                <T size={13} color={colors.sub}>{t(body)}</T>
              </View>
            </View>
          ))}
        </ListGroup>
      </Section>

      <Section title={t('faqTitle')}>
        {FAQ.map(([q, a]) => <Faq key={q} q={t(q)} a={t(a)} />)}
      </Section>

      <Section>
        <View style={{ flexDirection: 'row', alignItems: 'center', gap: space.s }}>
          <Bell size={14} color={colors.sub} />
          <T size={12} color={colors.sub} style={{ flex: 1 }}>{t('helpFootnote')}</T>
        </View>
      </Section>
    </Screen>
  );
}

function Faq({ q, a }: { q: string; a: string }) {
  const [open, setOpen] = useState(false);
  return (
    <Card style={{ gap: open ? space.s : 0 }}>
      <Pressable accessibilityRole="button" accessibilityState={{ expanded: open }} onPress={() => setOpen(!open)}
        style={{ flexDirection: 'row', alignItems: 'center', gap: space.m, minHeight: 32 }}>
        <T size={14} weight={700} style={{ flex: 1 }}>{q}</T>
        <View style={{ transform: [{ rotate: open ? '90deg' : '0deg' }] }}><ChevronRight size={18} color={colors.sub} /></View>
      </Pressable>
      {open ? <T size={13} color={colors.sub}>{a}</T> : null}
    </Card>
  );
}

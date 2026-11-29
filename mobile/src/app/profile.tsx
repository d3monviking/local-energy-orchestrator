// Profile: this household, links to manage it, language and text size.
import { router } from 'expo-router';
import { Bell, CircleHelp, ClipboardList, Gauge, History, Plug, Repeat, ShieldCheck, Sun, Type } from '@/icons';
import { View } from 'react-native';

import { useApi } from '@/api/client';
import type { Consent, Profile } from '@/api/types';
import { Button, Card, IconBox, ListGroup, ListRow, Screen, Section, Segmented, T, Toggle } from '@/components/ui';
import { RUN_LABELS } from '@/replay';
import { ROLE_ICON } from '@/roles';
import { useApp } from '@/state';
import { colors, radius, space } from '@/theme';

export default function ProfileScreen() {
  const { household, t, td, lang, runId, largeText, update } = useApp();
  const consent = useApi<Consent[]>(household ? `/api/household/${household.household_id}/consent` : null, { scoped: false });
  const profile = useApi<Profile>(household ? `/api/household/${household.household_id}/profile` : null, { scoped: false });
  const p = profile.data;
  const granted = consent.data?.filter((c) => c.granted).length;
  const RoleIcon = household ? ROLE_ICON[household.role] : null;

  return (
    <Screen onRefresh={() => { consent.refresh(); profile.refresh(); }} refreshing={consent.loading}>
      {household && RoleIcon ? (
        <Section>
          <Card style={{ flexDirection: 'row', alignItems: 'center', gap: space.l }}>
            <View style={{ width: 56, height: 56, borderRadius: radius.full, backgroundColor: colors.primary, alignItems: 'center', justifyContent: 'center' }}>
              <RoleIcon size={24} color={colors.onPrimary} />
            </View>
            <View style={{ flex: 1 }}>
              <T size={16} weight={700}>{td(`role_${household.role}`, household.role)}</T>
              <T size={13} mono color={colors.sub}>{household.household_id} · {t('phase')} {household.phase ?? '–'}</T>
              <T size={12} color={colors.sub} lines={2}>{household.description}</T>
            </View>
          </Card>
        </Section>
      ) : null}

      {p ? (
        <Section title={t('connection')}>
          <ListGroup>
            <ListRow first icon={Plug} title={t('sanctionedLoad')}
              trailing={<T size={14} weight={700} mono>{p.sanctioned_load_kw ?? '–'} kW</T>} />
            <ListRow icon={Sun} title={t('rooftopSolar')}
              trailing={<T size={14} weight={700} mono>{p.has_pv && p.pv_kwp ? `${p.pv_kwp} kWp` : t('noSolar')}</T>} />
            <ListRow icon={ClipboardList} title={t('connectionType')}
              trailing={<T size={14} weight={700}>{p.is_business ? t('business') : t('homeConn')}</T>} />
          </ListGroup>
        </Section>
      ) : null}

      {p?.backup ? (
        <Section title={t('backupRegistration')}>
          <ListGroup>
            <ListRow first icon={ShieldCheck} title={t('category')}
              trailing={<T size={14} weight={700}>{td(`category_${p.backup.category}`, p.backup.category)}</T>} />
            <ListRow icon={History} title={t('priority')} trailing={<T size={14} weight={700} mono>{p.backup.priority_class}</T>} />
            <ListRow icon={Gauge} title={t('maxCurrent')} trailing={<T size={14} weight={700} mono>{p.backup.max_current_a} A</T>} />
          </ListGroup>
        </Section>
      ) : null}

      <Section title={t('manage')}>
        <ListGroup>
          <ListRow first icon={Bell} title={t('alertsTitle')} description={t('alertsSub')} onPress={() => router.push('/alerts')} />
          <ListRow icon={Gauge} title={t('consentTitle')}
            description={granted !== undefined ? `${granted} / ${consent.data?.length ?? 4} ${t('on')}` : undefined}
            onPress={() => router.push('/consents')} />
          <ListRow icon={ClipboardList} title={t('joinProgramme')} description={t('joinDesc')} onPress={() => router.push('/enrol')} />
          {p?.backup ? (
            <ListRow icon={ShieldCheck} title={t('backupTitle')} description={t('backupRowDesc')} onPress={() => router.push('/backup')} />
          ) : null}
          <ListRow icon={CircleHelp} title={t('helpTitle')} description={t('helpRowDesc')} onPress={() => router.push('/help')} />
          <ListRow icon={History} title={t('replaySettings')} description={RUN_LABELS[runId]?.[lang] ?? runId} onPress={() => router.push('/settings')} />
        </ListGroup>
      </Section>

      <Section title={t('language')}>
        <Segmented options={[{ key: 'en', label: 'English' }, { key: 'kn', label: 'ಕನ್ನಡ' }]} value={lang} onChange={(l) => update({ lang: l })} />
      </Section>

      <Section title={t('display')}>
        <Card style={{ flexDirection: 'row', alignItems: 'center', gap: space.m }}>
          <IconBox icon={Type} size={40} />
          <View style={{ flex: 1 }}>
            <T size={15} weight={600}>{t('largeText')}</T>
            <T size={12} color={colors.sub}>{t('largeTextDesc')}</T>
          </View>
          <Toggle value={largeText} onChange={(v) => update({ largeText: v })} label={t('largeText')} />
        </Card>
      </Section>

      <Section>
        <Button label={t('switchHousehold')} kind="outline" icon={Repeat} onPress={() => router.push('/picker')} />
        <T size={11} color={colors.sub} style={{ textAlign: 'center', marginTop: space.s }}>{t('version')}</T>
      </Section>
    </Screen>
  );
}

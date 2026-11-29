// Welcome + demo household picker (GET /api/demo/households).
import { router } from 'expo-router';
import { MessageSquare, Zap } from '@/icons';
import { View } from 'react-native';

import { useApi } from '@/api/client';
import type { DemoHousehold } from '@/api/types';
import { Card, IconBox, Notice, Screen, Section, Segmented, Status, T } from '@/components/ui';
import { ROLE_ICON } from '@/roles';
import { useApp } from '@/state';
import { colors, radius, space, tint } from '@/theme';

export default function Picker() {
  const { update, household, t, td, lang } = useApp();
  const demo = useApi<DemoHousehold[]>('/api/demo/households', { scoped: false });

  function choose(h: DemoHousehold) {
    update({ household: h });
    router.replace('/');
  }

  return (
    <Screen safeTop onRefresh={demo.refresh} refreshing={demo.loading}>
      <Section style={{ gap: space.m }}>
        <View style={{ flexDirection: 'row', alignItems: 'center', gap: space.m }}>
          <View style={{ width: 48, height: 48, borderRadius: radius.m + 2, backgroundColor: colors.primary, alignItems: 'center', justifyContent: 'center' }}>
            <Zap size={24} color={colors.solar} fill={colors.solar} />
          </View>
          <T size={26} weight={800}>{t('appName')}</T>
        </View>
        <T size={26} weight={800}>{t('welcomeTitle')}</T>
        <T size={14} color={colors.sub}>{t('welcomeBody')}</T>
      </Section>

      <Section>
        <Segmented options={[{ key: 'en', label: 'English' }, { key: 'kn', label: 'ಕನ್ನಡ' }]} value={lang} onChange={(l) => update({ lang: l })} />
      </Section>

      <Section title={t('pickTitle')}>
        <T size={13} color={colors.sub}>{t('pickIntro')}</T>
      </Section>
      <Status api={demo} />
      <Section style={{ gap: space.m }}>
        {(demo.data ?? []).map((h) => {
          const selected = household?.household_id === h.household_id && household.role === h.role;
          return (
            <Card key={`${h.role}-${h.household_id}`} onPress={() => choose(h)} label={td(`role_${h.role}`, h.role)}
              style={[{ flexDirection: 'row', gap: space.m, alignItems: 'flex-start' },
                      selected && { borderColor: colors.primary, backgroundColor: tint(colors.secondary, 0.5) }]}>
              <IconBox icon={ROLE_ICON[h.role]} tone={h.role === 'backup_premise' ? 'warning' : h.role === 'pv_home' || h.role === 'pump_home' ? 'solar' : 'primary'} />
              <View style={{ flex: 1, gap: 2 }}>
                <T size={16} weight={700}>{td(`role_${h.role}`, h.role)}</T>
                <T size={12} mono color={colors.sub}>{h.household_id} · {t('phase')} {h.phase ?? '–'}</T>
                <T size={13}>{h.description}</T>
              </View>
            </Card>
          );
        })}
      </Section>

      <Section>
        <Notice icon={MessageSquare} tone="neutral"><T size={13} color={colors.sub}>{t('noSmartphone')}</T></Notice>
      </Section>
    </Screen>
  );
}

// Demo household picker (GET /api/demo/households).
import { router } from 'expo-router';
import { Pressable, View } from 'react-native';

import { useApi } from '@/api/client';
import type { DemoHousehold } from '@/api/types';
import { Card, Screen, Status, T } from '@/components/ui';
import { useApp } from '@/state';
import { colors, space } from '@/theme';

export default function Picker() {
  const { update, household, t, td, lang } = useApp();
  const demo = useApi<DemoHousehold[]>('/api/demo/households', { scoped: false });

  function choose(h: DemoHousehold) {
    update({ household: h });
    router.replace('/');
  }

  return (
    <Screen onRefresh={demo.refresh} refreshing={demo.loading}>
      <T size={15} color={colors.muted}>{t('pickIntro')}</T>
      <View style={{ flexDirection: 'row', gap: space.s }}>
        {(['en', 'kn'] as const).map((l) => (
          <Pressable key={l} accessibilityRole="button" onPress={() => update({ lang: l })}
            style={{ paddingHorizontal: space.l, paddingVertical: space.s, borderRadius: 999, borderWidth: 1.5,
                     borderColor: colors.brand, backgroundColor: lang === l ? colors.brand : colors.card }}>
            <T weight="600" color={lang === l ? '#FFFFFF' : colors.brand}>{l === 'en' ? 'English' : 'ಕನ್ನಡ'}</T>
          </Pressable>
        ))}
      </View>
      <Status api={demo} />
      {(demo.data ?? []).map((h) => {
        const selected = household?.household_id === h.household_id;
        return (
          <Pressable key={`${h.role}-${h.household_id}`} accessibilityRole="button" onPress={() => choose(h)}>
            {({ pressed }) => (
              <Card tone={selected ? { bg: colors.brandSoft, border: colors.brand } : undefined} style={{ opacity: pressed ? 0.8 : 1 }}>
                <T size={18} weight="700">{td(`role_${h.role}`, h.role)}</T>
                <T size={14} color={colors.muted}>{h.household_id} · {t('phase')} {h.phase ?? '–'}</T>
                <T size={15}>{h.description}</T>
              </Card>
            )}
          </Pressable>
        );
      })}
    </Screen>
  );
}

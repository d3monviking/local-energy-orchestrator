// First launch: three slides on what LEO does (forecast, earn, backup),
// then the demo household picker.
import { router } from 'expo-router';
import { useState } from 'react';
import { Pressable, View } from 'react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';

import { Gift, ShieldCheck, Sun, type LucideIcon } from '@/icons';
import { Button, Segmented, T } from '@/components/ui';
import type { StringKey } from '@/i18n';
import { useApp } from '@/state';
import { colors, radius, space } from '@/theme';

const SLIDES: { icon: LucideIcon; bg: string; fg: string; title: StringKey; body: StringKey }[] = [
  { icon: Sun, bg: colors.accent, fg: colors.solar, title: 'slide1Title', body: 'slide1Body' },
  { icon: Gift, bg: colors.secondary, fg: colors.primary, title: 'slide2Title', body: 'slide2Body' },
  { icon: ShieldCheck, bg: colors.surface, fg: colors.success, title: 'slide3Title', body: 'slide3Body' },
];

export default function Onboarding() {
  const { t, lang, update } = useApp();
  const insets = useSafeAreaInsets();
  const [i, setI] = useState(0);
  const slide = SLIDES[i];
  const last = i === SLIDES.length - 1;
  const done = () => { update({ onboarded: true }); router.replace('/picker'); };
  const Icon = slide.icon;

  return (
    <View style={{ flex: 1, backgroundColor: colors.bg, paddingTop: insets.top + space.s, paddingBottom: insets.bottom + space.l,
                   paddingHorizontal: space.xl }}>
      <View style={{ flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', gap: space.m }}>
        <View style={{ width: 170 }}>
          <Segmented options={[{ key: 'en', label: 'English' }, { key: 'kn', label: 'ಕನ್ನಡ' }]} value={lang} onChange={(l) => update({ lang: l })} />
        </View>
        <Pressable accessibilityRole="button" onPress={done} hitSlop={12} style={{ padding: space.s }}>
          <T size={14} weight={600} color={colors.sub}>{t('skip')}</T>
        </Pressable>
      </View>

      <View style={{ flex: 1, justifyContent: 'center', gap: space.l }}>
        <View style={{ alignSelf: 'center', width: '80%', aspectRatio: 1, maxWidth: 300, borderRadius: radius.xl + 8, backgroundColor: slide.bg,
                       alignItems: 'center', justifyContent: 'center' }}>
          <Icon size={120} color={slide.fg} strokeWidth={1.4} />
        </View>
        <View style={{ flexDirection: 'row', gap: 6, marginTop: space.l }} accessible accessibilityLabel={`${i + 1} / ${SLIDES.length}`}>
          {SLIDES.map((s, k) => (
            <View key={s.title} style={{ height: 6, borderRadius: 3, width: k === i ? 32 : 6, backgroundColor: k === i ? colors.primary : colors.border }} />
          ))}
        </View>
        <T size={26} weight={800}>{t(slide.title)}</T>
        <T size={15} color={colors.sub}>{t(slide.body)}</T>
      </View>

      <View style={{ flexDirection: 'row', gap: space.m }}>
        {i > 0 ? <View style={{ width: 110 }}><Button label={t('back')} kind="outline" onPress={() => setI(i - 1)} /></View> : null}
        <View style={{ flex: 1 }}><Button label={last ? t('getStarted') : t('next')} onPress={() => (last ? done() : setI(i + 1))} /></View>
      </View>
    </View>
  );
}

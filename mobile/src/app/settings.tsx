// Settings: replay (recorded day + moment), language, text size, server.
import { router } from 'expo-router';
import { useState } from 'react';
import { Pressable, Switch, TextInput, View } from 'react-native';

import { useApi } from '@/api/client';
import type { Run } from '@/api/types';
import { Button, Card, Screen, Status, T } from '@/components/ui';
import { defaultApiUrl } from '@/config';
import { momentsFor, RUN_LABELS } from '@/replay';
import { useApp } from '@/state';
import { colors, radius, space } from '@/theme';

function Choice({ label, selected, onPress }: { label: string; selected: boolean; onPress: () => void }) {
  return (
    <Pressable accessibilityRole="button" accessibilityState={{ selected }} onPress={onPress}
      style={{ paddingHorizontal: space.m, paddingVertical: space.s, borderRadius: radius, borderWidth: 1.5,
               borderColor: selected ? colors.brand : colors.border, backgroundColor: selected ? colors.brandSoft : colors.card }}>
      <T size={15} weight={selected ? '700' : '400'} color={selected ? colors.brand : colors.text}>{label}</T>
    </Pressable>
  );
}

export default function Settings() {
  const app = useApp();
  const { t, lang, runId, at, update } = app;
  const runs = useApi<Run[]>('/api/runs', { scoped: false });
  const run = runs.data?.find((r) => r.run_id === runId);
  const [url, setUrl] = useState(app.apiUrlOverride ?? '');

  return (
    <Screen>
      <Card>
        <T size={17} weight="700">{t('run')}</T>
        <Status api={runs} />
        <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: space.s }}>
          {(runs.data ?? []).map((r) => (
            <Choice key={r.run_id} label={RUN_LABELS[r.run_id]?.[lang] ?? r.run_id} selected={r.run_id === runId}
              onPress={() => update({ runId: r.run_id, at: null })} />
          ))}
        </View>
      </Card>

      {run ? (
        <Card>
          <T size={17} weight="700">{t('time')}</T>
          <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: space.s }}>
            <Choice label={t('replayWhole')} selected={at === null} onPress={() => update({ at: null })} />
            {momentsFor(run).map((m) => (
              <Choice key={m.key} label={m.label[lang]} selected={at === m.at} onPress={() => update({ at: m.at })} />
            ))}
          </View>
        </Card>
      ) : null}

      <Card>
        <T size={17} weight="700">{t('language')}</T>
        <View style={{ flexDirection: 'row', gap: space.s }}>
          <Choice label="English" selected={lang === 'en'} onPress={() => update({ lang: 'en' })} />
          <Choice label="ಕನ್ನಡ" selected={lang === 'kn'} onPress={() => update({ lang: 'kn' })} />
        </View>
        <View style={{ flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', marginTop: space.s }}>
          <T size={16}>{t('largeText')}</T>
          <Switch value={app.largeText} onValueChange={(v) => update({ largeText: v })}
            trackColor={{ true: colors.brand, false: colors.border }} />
        </View>
      </Card>

      <Card>
        <T size={17} weight="700">{t('apiUrl')}</T>
        <T size={13} color={colors.muted}>{t('apiUrlHint')}: {defaultApiUrl()}</T>
        <TextInput value={url} onChangeText={setUrl} placeholder={defaultApiUrl()} autoCapitalize="none" autoCorrect={false}
          keyboardType="url" style={{ borderWidth: 1, borderColor: colors.border, borderRadius: radius, padding: space.m,
                                      fontSize: app.fs(15), color: colors.text, backgroundColor: colors.card }} />
        <View style={{ flexDirection: 'row', gap: space.s }}>
          <View style={{ flex: 1 }}><Button label={t('save')} onPress={() => update({ apiUrlOverride: url.trim().replace(/\/+$/, '') || null })} /></View>
          <View style={{ flex: 1 }}><Button label={t('reset')} kind="secondary" onPress={() => { setUrl(''); update({ apiUrlOverride: null }); }} /></View>
        </View>
      </Card>

      <Button label={t('switchHousehold')} kind="secondary" onPress={() => router.push('/picker')} />
    </Screen>
  );
}

// Replay and server: which recorded day and moment to show, and where the
// API is. (Language and text size are on Profile.)
import { History } from '@/icons';
import { useState } from 'react';
import { Pressable, TextInput, View } from 'react-native';

import { useApi } from '@/api/client';
import type { Run } from '@/api/types';
import { Button, Card, Notice, Screen, Section, Status, T } from '@/components/ui';
import { defaultApiUrl } from '@/config';
import { momentsFor, RUN_LABELS } from '@/replay';
import { useApp } from '@/state';
import { colors, fonts, radius, space } from '@/theme';

function Choice({ label, selected, onPress }: { label: string; selected: boolean; onPress: () => void }) {
  return (
    <Pressable accessibilityRole="button" accessibilityState={{ selected }} onPress={onPress}
      style={{ minHeight: 40, justifyContent: 'center', paddingHorizontal: space.m, borderRadius: radius.m, borderWidth: 1,
               borderColor: selected ? colors.primary : colors.border, backgroundColor: selected ? colors.secondary : colors.card }}>
      <T size={14} weight={selected ? 700 : 500} color={selected ? colors.onSecondary : colors.text}>{label}</T>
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
      <Section>
        <Notice icon={History}><T size={13} color={colors.onSecondary}>{t('replayHint')}</T></Notice>
      </Section>
      <Status api={runs} />

      <Section title={t('run')}>
        <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: space.s }}>
          {(runs.data ?? []).map((r) => (
            <Choice key={r.run_id} label={RUN_LABELS[r.run_id]?.[lang] ?? r.run_id} selected={r.run_id === runId}
              onPress={() => update({ runId: r.run_id, at: null })} />
          ))}
        </View>
      </Section>

      {run ? (
        <Section title={t('time')}>
          <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: space.s }}>
            <Choice label={t('replayWhole')} selected={at === null} onPress={() => update({ at: null })} />
            {momentsFor(run).map((m) => (
              <Choice key={m.key} label={m.label[lang]} selected={at === m.at} onPress={() => update({ at: m.at })} />
            ))}
          </View>
        </Section>
      ) : null}

      <Section title={t('apiUrl')}>
        <Card>
          <T size={12} color={colors.sub}>{t('apiUrlHint')}: {defaultApiUrl()}</T>
          <TextInput value={url} onChangeText={setUrl} placeholder={defaultApiUrl()} placeholderTextColor={colors.sub}
            autoCapitalize="none" autoCorrect={false} keyboardType="url"
            style={{ borderWidth: 1, borderColor: colors.border, borderRadius: radius.m, padding: space.m, minHeight: 48,
                     fontSize: app.fs(14), fontFamily: fonts.mono600, color: colors.text, backgroundColor: colors.bg }} />
          <View style={{ flexDirection: 'row', gap: space.s }}>
            <View style={{ flex: 1 }}><Button label={t('save')} onPress={() => update({ apiUrlOverride: url.trim().replace(/\/+$/, '') || null })} /></View>
            <View style={{ flex: 1 }}><Button label={t('reset')} kind="outline" onPress={() => { setUrl(''); update({ apiUrlOverride: null }); }} /></View>
          </View>
        </Card>
      </Section>
    </Screen>
  );
}

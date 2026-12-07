// Replay and server: which recorded day and moment to show, and where the
// API is. (Language and text size are on Profile.)
import { History, Pause, Play, Radio } from '@/icons';
import { useState } from 'react';
import { Pressable, TextInput, View } from 'react-native';

import { useApi } from '@/api/client';
import type { Run } from '@/api/types';
import { Button, Card, IconBox, Notice, Screen, Section, Status, T, Toggle } from '@/components/ui';
import { defaultApiUrl, SHARED_REPLAY } from '@/config';
import { formatIst, momentsFor, RUN_LABELS } from '@/replay';
import { useReplayControls } from '@/replay-clock';
import { useApp } from '@/state';
import { colors, fonts, radius, space } from '@/theme';

const SPEEDS: [number, Record<'en' | 'kn', string>][] = [
  [60, { en: '1 min / s', kn: '1 ನಿಮಿಷ / ಸೆ' }], [360, { en: '1 h / 10 s', kn: '1 ಗಂ / 10 ಸೆ' }],
  [1800, { en: '30 min / s', kn: '30 ನಿಮಿಷ / ಸೆ' }], [3600, { en: '1 h / s', kn: '1 ಗಂ / ಸೆ' }],
];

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
  const { t, lang, runId, at, update, follow, following, shared } = app;
  const runs = useApi<Run[]>('/api/runs', { scoped: false });
  const run = runs.data?.find((r) => r.run_id === runId);
  const [url, setUrl] = useState(app.apiUrlOverride ?? '');
  const control = useReplayControls();
  const [controlError, setControlError] = useState<string | null>(null);
  const act = async (action: Parameters<typeof control>[0], body?: object) => setControlError(await control(action, body));

  // While following, choosing a day or a moment moves the shared clock
  // (for everyone watching); it can only be set within the run's day.
  const chooseRun = (id: string) => (follow ? act('load', { run_id: id }) : update({ runId: id, at: null }));
  const ms = (iso: string) => new Date(iso).getTime();
  const moments = run ? momentsFor(run).filter((m) => !follow || (ms(m.at) >= ms(run.sim_start) && ms(m.at) <= ms(run.sim_end))) : [];
  const chooseMoment = (iso: string | null) => (follow ? iso && act('seek', { sim_time: iso }) : update({ at: iso }));

  return (
    <Screen>
      <Section>
        <Notice icon={History}><T size={13} color={colors.onSecondary}>{t('replayHint')}</T></Notice>
      </Section>
      <Status api={runs} />

      {SHARED_REPLAY ? (
      <Section>
        <Card style={{ flexDirection: 'row', alignItems: 'center', gap: space.m }}>
          <IconBox icon={Radio} size={40} />
          <View style={{ flex: 1 }}>
            <T size={15} weight={600}>{t('followShared')}</T>
            <T size={12} color={colors.sub}>{t('followSharedDesc')}</T>
          </View>
          <Toggle value={follow} onChange={(v) => { setControlError(null); update({ follow: v }); }} label={t('followShared')} />
        </Card>
      </Section>
      ) : null}

      {follow ? (
        <Section title={t('sharedClock')}>
          <Card>
            <T size={14} weight={600}>
              {!shared ? t('loading') : !shared.reachable ? t('sharedUnreachable') : !following ? t('sharedWaiting')
                : `${RUN_LABELS[runId]?.[lang] ?? runId} · ${at ? formatIst(at, lang) : ''}`}
            </T>
            {following ? (
              <>
                <View style={{ flexDirection: 'row', gap: space.s }}>
                  <View style={{ flex: 1 }}>
                    {shared?.playing
                      ? <Button label={t('pause')} kind="outline" icon={Pause} onPress={() => act('pause')} />
                      : <Button label={t('play')} icon={Play} onPress={() => act('play')} />}
                  </View>
                </View>
                <T size={12} color={colors.sub}>{t('speed')}</T>
                <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: space.s }}>
                  {SPEEDS.map(([v, label]) => (
                    <Choice key={v} label={label[lang]} selected={shared?.speed === v} onPress={() => act('speed', { speed: v })} />
                  ))}
                </View>
              </>
            ) : null}
            <T size={12} color={colors.sub}>{following ? t('sharedDayHint') : t('sharedControlsHint')}</T>
            {controlError ? <T size={12} color={colors.danger}>{controlError}</T> : null}
          </Card>
        </Section>
      ) : null}

      {/* While following a loaded day, the day isn't changed from the phone:
          a web page following the clock keeps its own day and would show
          mismatched data. With nothing loaded yet, the phone can start one. */}
      {!following ? (
        <Section title={t('run')}>
          <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: space.s }}>
            {(runs.data ?? []).map((r) => (
              <Choice key={r.run_id} label={RUN_LABELS[r.run_id]?.[lang] ?? r.run_id} selected={r.run_id === runId}
                onPress={() => chooseRun(r.run_id)} />
            ))}
          </View>
        </Section>
      ) : null}

      {run ? (
        <Section title={t('time')}>
          <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: space.s }}>
            {!follow ? <Choice label={t('replayWhole')} selected={at === null} onPress={() => chooseMoment(null)} /> : null}
            {moments.map((m) => (
              <Choice key={m.key} label={m.label[lang]} selected={at === m.at} onPress={() => chooseMoment(m.at)} />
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

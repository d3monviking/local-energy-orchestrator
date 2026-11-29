// Small shared building blocks. Every text size goes through `fs` so the
// large-text setting applies everywhere.
import { router } from 'expo-router';
import type { ReactNode } from 'react';
import { ActivityIndicator, Pressable, RefreshControl, ScrollView, StyleSheet, Text, View, type TextStyle, type ViewStyle } from 'react-native';

import type { ApiState } from '../api/client';
import { formatIst, RUN_LABELS } from '../replay';
import { useApp } from '../state';
import { colors, minTouch, radius, space } from '../theme';

export function T({ children, size = 16, weight = '400', color = colors.text, style }: {
  children: ReactNode; size?: number; weight?: TextStyle['fontWeight']; color?: string; style?: TextStyle;
}) {
  const { fs } = useApp();
  return <Text style={[{ fontSize: fs(size), lineHeight: fs(size) * 1.35, fontWeight: weight, color }, style]}>{children}</Text>;
}

export function Screen({ children, onRefresh, refreshing = false }: {
  children: ReactNode; onRefresh?: () => void; refreshing?: boolean;
}) {
  return (
    <ScrollView
      style={{ flex: 1, backgroundColor: colors.bg }}
      contentContainerStyle={{ padding: space.l, gap: space.m, paddingBottom: space.xl * 2 }}
      refreshControl={onRefresh ? <RefreshControl refreshing={refreshing} onRefresh={onRefresh} /> : undefined}>
      {children}
    </ScrollView>
  );
}

export function Card({ children, tone, style }: { children: ReactNode; tone?: { bg: string; border: string }; style?: ViewStyle }) {
  return (
    <View style={[styles.card, tone ? { backgroundColor: tone.bg, borderColor: tone.border } : null, style]}>{children}</View>
  );
}

export function Pill({ label, color, bg }: { label: string; color: string; bg: string }) {
  return (
    <View style={{ alignSelf: 'flex-start', backgroundColor: bg, borderRadius: 999, paddingHorizontal: 10, paddingVertical: 3 }}>
      <T size={13} weight="600" color={color}>{label}</T>
    </View>
  );
}

export function Button({ label, onPress, kind = 'primary', disabled }: {
  label: string; onPress: () => void; kind?: 'primary' | 'secondary'; disabled?: boolean;
}) {
  const primary = kind === 'primary';
  return (
    <Pressable
      accessibilityRole="button"
      onPress={onPress}
      disabled={disabled}
      style={({ pressed }) => [
        styles.button,
        { backgroundColor: primary ? colors.brand : colors.card, borderColor: colors.brand, opacity: disabled ? 0.5 : pressed ? 0.8 : 1 },
      ]}>
      <T size={16} weight="600" color={primary ? '#FFFFFF' : colors.brand}>{label}</T>
    </Pressable>
  );
}

/** A tappable row (settings, menus). */
export function Row({ label, value, onPress }: { label: string; value?: string; onPress?: () => void }) {
  return (
    <Pressable accessibilityRole={onPress ? 'button' : undefined} onPress={onPress}
      style={({ pressed }) => [styles.row, { opacity: pressed ? 0.7 : 1 }]}>
      <T size={16} style={{ flex: 1 }}>{label}</T>
      {value ? <T size={15} color={colors.muted}>{value}</T> : null}
      {onPress ? <T size={18} color={colors.muted}>›</T> : null}
    </Pressable>
  );
}

/** Which recorded day and moment the app is showing; tap to change. */
export function ReplayBar() {
  const { runId, at, lang, t } = useApp();
  const runLabel = RUN_LABELS[runId]?.[lang] ?? runId;
  return (
    <Pressable accessibilityRole="button" onPress={() => router.push('/settings')} style={styles.replay}>
      <View style={{ flex: 1 }}>
        <T size={12} color={colors.info} weight="600">{t('replay').toUpperCase()} · {runLabel}</T>
        <T size={15} weight="600" color={colors.text}>{at ? formatIst(at, lang) : t('replayWhole')}</T>
      </View>
      <T size={14} color={colors.info} weight="600">{t('change')}</T>
    </Pressable>
  );
}

/** Loading / offline / error states for a screen's main request. */
export function Status<T>({ api }: { api: ApiState<T> }) {
  const { t } = useApp();
  if (api.loading && !api.data) {
    return (
      <View style={{ padding: space.xl, alignItems: 'center', gap: space.s }}>
        <ActivityIndicator color={colors.brand} />
        <T color={colors.muted}>{t('loading')}</T>
      </View>
    );
  }
  if (api.offline && api.data) {
    return <Card tone={{ bg: colors.backupSoft, border: colors.backup }}><T size={14} color={colors.backup}>{t('offline')}</T></Card>;
  }
  if (api.error && !api.data) {
    return (
      <Card tone={{ bg: colors.outageSoft, border: colors.outage }}>
        <T weight="600" color={colors.outage}>{api.offline ? t('offlineNoData') : api.error}</T>
        {api.offline ? <T size={13} color={colors.muted}>{api.error}</T> : null}
        <View style={{ marginTop: space.s }}><Button label={t('retry')} kind="secondary" onPress={api.refresh} /></View>
      </Card>
    );
  }
  return null;
}

export function rupees(paise: number): string {
  const r = paise / 100;
  return `₹${Number.isInteger(r) ? r : r.toFixed(2)}`;
}

const styles = StyleSheet.create({
  card: { backgroundColor: colors.card, borderRadius: radius, borderWidth: 1, borderColor: colors.border, padding: space.l, gap: space.s },
  button: { minHeight: minTouch, borderRadius: radius, borderWidth: 1.5, alignItems: 'center', justifyContent: 'center', paddingHorizontal: space.l },
  row: { minHeight: minTouch, flexDirection: 'row', alignItems: 'center', gap: space.s, paddingVertical: space.s, borderBottomWidth: StyleSheet.hairlineWidth, borderBottomColor: colors.border },
  replay: { flexDirection: 'row', alignItems: 'center', gap: space.m, backgroundColor: colors.infoSoft, borderRadius: radius, padding: space.m },
});

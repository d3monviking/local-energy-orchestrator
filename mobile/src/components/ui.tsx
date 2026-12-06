// Shared building blocks in the LEO design's style. Every text size goes
// through `fs` so the large-text setting applies everywhere.
import { router } from 'expo-router';
import { ChevronRight, CloudOff, History, type LucideIcon } from '@/icons';
import type { ReactNode } from 'react';
import {
  ActivityIndicator, Pressable, RefreshControl, ScrollView, StyleSheet, Switch, Text, View,
  type StyleProp, type TextStyle, type ViewStyle,
} from 'react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';

import type { ApiState } from '../api/client';
import { formatIst, RUN_LABELS } from '../replay';
import { useApp } from '../state';
import { colors, fonts, minTouch, radius, space, tint } from '../theme';

type Weight = 400 | 500 | 600 | 700 | 800;

/** Text. `mono` is for numbers (JetBrains Mono). In Kannada the system
 *  font is used, since the design fonts have no Kannada glyphs. */
export function T({ children, size = 15, weight = 400, color = colors.text, mono, style, lines }: {
  children: ReactNode; size?: number; weight?: Weight; color?: string; mono?: boolean;
  style?: StyleProp<TextStyle>; lines?: number;
}) {
  const { fs, lang } = useApp();
  const family = mono ? (weight >= 700 ? fonts.mono700 : fonts.mono600) : lang === 'kn' ? undefined : fonts[weight];
  return (
    <Text numberOfLines={lines}
      style={[{ fontSize: fs(size), lineHeight: Math.round(fs(size) * 1.4), color,
                fontFamily: family, fontWeight: family ? undefined : String(weight) as TextStyle['fontWeight'] }, style]}>
      {children}
    </Text>
  );
}

/** A scrolling page. Tab screens pass `safeTop` (they have no native header). */
export function Screen({ children, onRefresh, refreshing = false, safeTop }: {
  children: ReactNode; onRefresh?: () => void; refreshing?: boolean; safeTop?: boolean;
}) {
  const insets = useSafeAreaInsets();
  return (
    <ScrollView
      style={{ flex: 1, backgroundColor: colors.bg }}
      contentContainerStyle={{ paddingTop: (safeTop ? insets.top : 0) + space.l, paddingBottom: space.xl * 2, gap: space.l }}
      refreshControl={onRefresh ? <RefreshControl refreshing={refreshing} onRefresh={onRefresh} colors={[colors.primary]} /> : undefined}>
      {children}
    </ScrollView>
  );
}

/** Page title for tab screens (stack screens use the native header). */
export function PageHeader({ title, subtitle, right }: { title: string; subtitle?: string; right?: ReactNode }) {
  return (
    <View style={{ flexDirection: 'row', alignItems: 'center', gap: space.m, paddingHorizontal: space.l }}>
      <View style={{ flex: 1 }}>
        <T size={24} weight={800}>{title}</T>
        {subtitle ? <T size={13} color={colors.sub}>{subtitle}</T> : null}
      </View>
      {right}
    </View>
  );
}

/** A padded block with an optional small uppercase title and action. */
export function Section({ title, action, children, style }: {
  title?: string; action?: ReactNode; children: ReactNode; style?: StyleProp<ViewStyle>;
}) {
  return (
    <View style={[{ paddingHorizontal: space.l, gap: space.s }, style]}>
      {title || action ? (
        <View style={{ flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between' }}>
          {title ? <T size={12} weight={700} color={colors.sub} style={{ letterSpacing: 0.8 }}>{title.toUpperCase()}</T> : <View />}
          {action}
        </View>
      ) : null}
      {children}
    </View>
  );
}

export function Card({ children, style, onPress, label }: {
  children: ReactNode; style?: StyleProp<ViewStyle>; onPress?: () => void; label?: string;
}) {
  if (!onPress) return <View style={[styles.card, style]}>{children}</View>;
  return (
    <Pressable accessibilityRole="button" accessibilityLabel={label} onPress={onPress}
      style={({ pressed }) => [styles.card, style, pressed && { opacity: 0.85 }]}>
      {children}
    </Pressable>
  );
}

export type Tone = 'neutral' | 'success' | 'warning' | 'danger' | 'solar' | 'primary';

const PILL: Record<Tone, { bg: string; fg: string }> = {
  neutral: { bg: colors.surface, fg: colors.sub },
  success: { bg: tint(colors.success, 0.15), fg: colors.successText },
  warning: { bg: tint(colors.warning, 0.15), fg: colors.warningText },
  danger: { bg: tint(colors.danger, 0.12), fg: colors.danger },
  solar: { bg: tint(colors.solar, 0.25), fg: colors.onSolar },
  primary: { bg: colors.secondary, fg: colors.onSecondary },
};

export function Pill({ label, tone = 'neutral', style }: { label: string; tone?: Tone; style?: StyleProp<ViewStyle> }) {
  const c = PILL[tone];
  return (
    <View style={[{ alignSelf: 'flex-start', backgroundColor: c.bg, borderRadius: radius.full, paddingHorizontal: 9, paddingVertical: 2 }, style]}>
      <T size={12} weight={700} color={c.fg}>{label}</T>
    </View>
  );
}

const ICON_BOX: Record<Tone, { bg: string; fg: string }> = {
  neutral: { bg: colors.surface, fg: colors.sub },
  success: { bg: tint(colors.success, 0.15), fg: colors.successText },
  warning: { bg: tint(colors.warning, 0.15), fg: colors.warningText },
  danger: { bg: tint(colors.danger, 0.1), fg: colors.danger },
  solar: { bg: tint(colors.solar, 0.25), fg: colors.onSolar },
  primary: { bg: colors.secondary, fg: colors.onSecondary },
};

/** A rounded square holding an icon. */
export function IconBox({ icon: Icon, tone = 'primary', size = 44 }: { icon: LucideIcon; tone?: Tone; size?: number }) {
  const c = ICON_BOX[tone];
  return (
    <View style={{ width: size, height: size, borderRadius: radius.m, backgroundColor: c.bg, alignItems: 'center', justifyContent: 'center' }}>
      <Icon size={Math.round(size * 0.46)} color={c.fg} />
    </View>
  );
}

export function Button({ label, onPress, kind = 'primary', disabled, busy, icon: Icon }: {
  label: string; onPress: () => void; kind?: 'primary' | 'outline' | 'danger'; disabled?: boolean; busy?: boolean; icon?: LucideIcon;
}) {
  const primary = kind === 'primary';
  const fg = primary ? colors.onPrimary : kind === 'danger' ? colors.danger : colors.text;
  return (
    <Pressable
      accessibilityRole="button"
      accessibilityState={{ disabled: disabled || busy, busy }}
      onPress={onPress}
      disabled={disabled || busy}
      style={({ pressed }) => [
        styles.button,
        primary ? { backgroundColor: colors.primary } : { backgroundColor: colors.card, borderWidth: 1, borderColor: colors.border },
        { opacity: disabled ? 0.4 : pressed ? 0.85 : 1 },
      ]}>
      {busy ? <ActivityIndicator color={fg} /> : Icon ? <Icon size={18} color={fg} /> : null}
      <T size={15} weight={700} color={fg}>{label}</T>
    </Pressable>
  );
}

/** A white rounded group of rows separated by hairlines. */
export function ListGroup({ children }: { children: ReactNode }) {
  return <View style={[styles.card, { padding: 0, gap: 0, overflow: 'hidden' }]}>{children}</View>;
}

export function ListRow({ icon, title, description, trailing, onPress, first }: {
  icon?: LucideIcon; title: string; description?: string; trailing?: ReactNode; onPress?: () => void; first?: boolean;
}) {
  return (
    <Pressable accessibilityRole={onPress ? 'button' : undefined} onPress={onPress} disabled={!onPress}
      style={({ pressed }) => [styles.row, !first && styles.rowDivider, pressed && { backgroundColor: colors.surface }]}>
      {icon ? <IconBox icon={icon} size={40} /> : null}
      <View style={{ flex: 1 }}>
        <T size={15} weight={600}>{title}</T>
        {description ? <T size={13} color={colors.sub} lines={2}>{description}</T> : null}
      </View>
      {trailing}
      {onPress ? <ChevronRight size={18} color={colors.sub} /> : null}
    </Pressable>
  );
}

/** Two or three equal options in a grey track (Open | Past, languages). */
export function Segmented<K extends string>({ options, value, onChange }: {
  options: { key: K; label: string }[]; value: K; onChange: (k: K) => void;
}) {
  return (
    <View accessibilityRole="tablist" style={{ flexDirection: 'row', backgroundColor: colors.surface, borderRadius: radius.m, padding: 4 }}>
      {options.map((o) => {
        const on = o.key === value;
        return (
          <Pressable key={o.key} accessibilityRole="tab" accessibilityState={{ selected: on }} onPress={() => onChange(o.key)}
            style={[{ flex: 1, minHeight: 40, borderRadius: radius.s, alignItems: 'center', justifyContent: 'center' },
                    on && { backgroundColor: colors.card, elevation: 1 }]}>
            <T size={14} weight={700} color={on ? colors.text : colors.sub}>{o.label}</T>
          </Pressable>
        );
      })}
    </View>
  );
}

export function Toggle({ value, onChange, label, disabled }: { value: boolean; onChange: (v: boolean) => void; label: string; disabled?: boolean }) {
  return (
    <Switch value={value} onValueChange={onChange} disabled={disabled} accessibilityLabel={label}
      trackColor={{ true: colors.primary, false: colors.border }} thumbColor={colors.card} />
  );
}

/** A soft explanatory box (green by default, amber for warnings). */
export function Notice({ icon: Icon, children, tone = 'primary', onPress }: {
  icon: LucideIcon; children: ReactNode; tone?: 'primary' | 'warning' | 'neutral'; onPress?: () => void;
}) {
  const c = tone === 'warning'
    ? { bg: tint(colors.warning, 0.1), border: tint(colors.warning, 0.4), fg: colors.warningText }
    : tone === 'neutral'
      ? { bg: colors.surface, border: colors.surface, fg: colors.sub }
      : { bg: colors.secondary, border: colors.secondary, fg: colors.onSecondary };
  return (
    <Pressable disabled={!onPress} onPress={onPress} accessibilityRole={onPress ? 'button' : undefined}
      style={{ flexDirection: 'row', gap: space.m, backgroundColor: c.bg, borderColor: c.border, borderWidth: 1, borderRadius: radius.l, padding: space.m + 2 }}>
      <Icon size={17} color={c.fg} style={{ marginTop: 2 }} />
      <View style={{ flex: 1, gap: 2 }}>{children}</View>
      {onPress ? <ChevronRight size={16} color={colors.sub} style={{ marginTop: 2 }} /> : null}
    </Pressable>
  );
}

/** Label above a bold value, for small fact tiles. */
export function Fact({ label, value, style }: { label: string; value: string; style?: StyleProp<ViewStyle> }) {
  return (
    <View style={[{ flex: 1, backgroundColor: tint(colors.card, 0.7), borderRadius: radius.m, padding: 10 }, style]}>
      <T size={10} weight={600} color={colors.sub} style={{ letterSpacing: 0.6 }}>{label.toUpperCase()}</T>
      <T size={14} weight={700}>{value}</T>
    </View>
  );
}

/** Which recorded day and moment the app is showing; tap to change. */
export function ReplayBar() {
  const { runId, at, lang, t, follow, following, shared, clockAt } = useApp();
  const runLabel = RUN_LABELS[runId]?.[lang] ?? runId;
  if (follow) {
    // Following the shared clock: a live dot while it plays.
    const status = !shared?.reachable ? t('sharedUnreachable') : !following ? t('sharedWaiting')
      : shared.playing ? t('sharedPlaying') : t('sharedPaused');
    const live = following && shared?.reachable && shared.playing;
    return (
      <View style={{ paddingHorizontal: space.l }}>
        <Pressable accessibilityRole="button" accessibilityLabel={`${t('followShared')}: ${runLabel}. ${status}. ${t('change')}`}
          onPress={() => router.push('/settings')}
          style={({ pressed }) => [styles.replay, pressed && { opacity: 0.85 }]}>
          <View style={{ width: 10, height: 10, borderRadius: 5, backgroundColor: live ? colors.danger : colors.sub }} />
          <View style={{ flex: 1 }}>
            <T size={11} weight={700} color={colors.onSecondary} style={{ letterSpacing: 0.6 }} lines={1}>
              {status.toUpperCase()}{following ? ` · ${runLabel}` : ''}
            </T>
            <T size={14} weight={600} lines={1}>{following && clockAt ? formatIst(clockAt, lang) : runLabel}</T>
          </View>
          <T size={13} weight={700} color={colors.primary}>{t('change')}</T>
        </Pressable>
      </View>
    );
  }
  return (
    <View style={{ paddingHorizontal: space.l }}>
      <Pressable accessibilityRole="button" accessibilityLabel={`${t('replay')}: ${runLabel}. ${t('change')}`}
        onPress={() => router.push('/settings')}
        style={({ pressed }) => [styles.replay, pressed && { opacity: 0.85 }]}>
        <History size={18} color={colors.onSecondary} />
        <View style={{ flex: 1 }}>
          <T size={11} weight={700} color={colors.onSecondary} style={{ letterSpacing: 0.6 }} lines={1}>
            {t('replay').toUpperCase()} · {runLabel}
          </T>
          <T size={14} weight={600} lines={1}>{at ? formatIst(at, lang) : t('replayWhole')}</T>
        </View>
        <T size={13} weight={700} color={colors.primary}>{t('change')}</T>
      </Pressable>
    </View>
  );
}

/** Loading / offline / error states for a screen's main request. */
export function Status<D>({ api }: { api: ApiState<D> }) {
  const { t } = useApp();
  if (api.loading && !api.data) {
    return (
      <View style={{ padding: space.xl, alignItems: 'center', gap: space.s }}>
        <ActivityIndicator color={colors.primary} />
        <T color={colors.sub}>{t('loading')}</T>
      </View>
    );
  }
  if (api.offline && api.data) {
    return (
      <Section>
        <Notice icon={CloudOff} tone="warning"><T size={13} weight={600} color={colors.warningText}>{t('offline')}</T></Notice>
      </Section>
    );
  }
  if (api.error && !api.data) {
    return (
      <Section>
        <Card style={{ borderColor: tint(colors.danger, 0.4), backgroundColor: tint(colors.danger, 0.06) }}>
          <T weight={700} color={colors.danger}>{api.offline ? t('offlineNoData') : api.error}</T>
          {api.offline ? <T size={13} color={colors.sub}>{api.error}</T> : null}
          <Button label={t('retry')} kind="outline" onPress={api.refresh} />
        </Card>
      </Section>
    );
  }
  return null;
}

export function rupees(paise: number): string {
  const r = paise / 100;
  return `₹${Number.isInteger(r) ? r : r.toFixed(2)}`;
}

const styles = StyleSheet.create({
  card: { backgroundColor: colors.card, borderRadius: radius.l + 4, borderWidth: 1, borderColor: colors.border, padding: space.l, gap: space.s },
  button: { minHeight: minTouch, borderRadius: radius.m, flexDirection: 'row', gap: space.s, alignItems: 'center', justifyContent: 'center', paddingHorizontal: space.l },
  row: { minHeight: 60, flexDirection: 'row', alignItems: 'center', gap: space.m, paddingHorizontal: space.l, paddingVertical: space.m },
  rowDivider: { borderTopWidth: StyleSheet.hairlineWidth, borderTopColor: colors.border },
  replay: { flexDirection: 'row', alignItems: 'center', gap: space.m, backgroundColor: colors.secondary, borderRadius: radius.l, paddingHorizontal: space.m + 2, paddingVertical: space.s + 2 },
});

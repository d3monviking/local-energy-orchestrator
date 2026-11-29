// Home: is the power on, what's happening tonight, what to do.
import { useApi } from '@/api/client';
import type { Home } from '@/api/types';
import { Card, Pill, ReplayBar, Screen, Status, T } from '@/components/ui';
import { formatIst } from '@/replay';
import { useApp } from '@/state';
import { colors } from '@/theme';

const GRID_TONE = {
  on: { bg: colors.onSoft, border: colors.on, fg: colors.on },
  outage: { bg: colors.outageSoft, border: colors.outage, fg: colors.outage },
  backup: { bg: colors.backupSoft, border: colors.backup, fg: colors.backup },
} as const;

export default function HomeScreen() {
  const { household, t, td, lang } = useApp();
  const home = useApi<Home>(household ? `/api/household/${household.household_id}/home` : null);
  const h = home.data;
  const tone = h ? GRID_TONE[h.grid] : null;

  return (
    <Screen onRefresh={home.refresh} refreshing={home.loading}>
      <ReplayBar />
      <Status api={home} />
      {h && tone ? (
        <>
          <Card tone={{ bg: tone.bg, border: tone.border }}>
            <T size={14} color={colors.muted}>{household?.household_id} · {t('phase')} {h.phase}</T>
            <T size={26} weight="800" color={tone.fg}>
              {h.grid === 'on' ? t('gridOn') : h.grid === 'outage' ? t('gridOutage') : t('gridBackup')}
            </T>
            {h.outage ? (
              <>
                <Pill label={h.outage.planned ? t('planned') : t('unplanned')} color={tone.fg} bg={colors.card} />
                <T size={15}>{t('since')} {formatIst(h.outage.since, lang, false)}
                  {h.outage.expected_end ? ` · ${t('expectedBack')} ${formatIst(h.outage.expected_end, lang, false)}` : ''}</T>
              </>
            ) : null}
            {h.backup ? (
              <>
                <T size={20} weight="700">{t('backupLimit')} {h.backup.limit_a} A ({h.backup.limit_kw} kW)</T>
                <T size={15}>{h.backup.drawn_kwh.toFixed(2)} kWh {t('usedSoFar')}</T>
              </>
            ) : null}
          </Card>

          {h.tonight ? (
            <Card>
              <T size={14} color={colors.muted}>{t('tonight')}</T>
              <T size={20} weight="700">{formatIst(h.tonight.peak_start, lang, false)} – {formatIst(h.tonight.peak_end, lang, false)}</T>
              <Pill label={td(`stress_${h.tonight.stress}`, h.tonight.stress)}
                color={h.tonight.stress === 'high' ? colors.outage : colors.backup}
                bg={h.tonight.stress === 'high' ? colors.outageSoft : colors.backupSoft} />
            </Card>
          ) : null}

          {h.next_action ? (
            <Card tone={{ bg: colors.brandSoft, border: colors.brand }}>
              <T size={14} color={colors.brand} weight="600">{t('nextAction')}</T>
              <T size={18} weight="700">{h.next_action.title}</T>
            </Card>
          ) : null}

          <Card>
            <T size={14} color={colors.muted}>{t('tip')}</T>
            <T size={16}>{h.tip}</T>
          </Card>
        </>
      ) : null}
    </Screen>
  );
}

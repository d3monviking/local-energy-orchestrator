// Offers: power-saving requests and the automated events this home is in.
// Replying and opting out arrive in B4.
import { useApi } from '@/api/client';
import type { Offer } from '@/api/types';
import { Card, Pill, ReplayBar, Screen, Status, T } from '@/components/ui';
import { formatIst } from '@/replay';
import { useApp } from '@/state';
import { colors } from '@/theme';

const STATUS_TONE: Record<string, { fg: string; bg: string }> = {
  open: { fg: colors.info, bg: colors.infoSoft },
  scheduled: { fg: colors.info, bg: colors.infoSoft },
  active: { fg: colors.backup, bg: colors.backupSoft },
  accepted: { fg: colors.on, bg: colors.onSoft },
  completed: { fg: colors.on, bg: colors.onSoft },
  declined: { fg: colors.muted, bg: colors.bg },
  expired: { fg: colors.muted, bg: colors.bg },
  overridden: { fg: colors.muted, bg: colors.bg },
};

export default function OffersScreen() {
  const { household, t, td, lang } = useApp();
  const offers = useApi<Offer[]>(household ? `/api/household/${household.household_id}/offers` : null);

  return (
    <Screen onRefresh={offers.refresh} refreshing={offers.loading}>
      <ReplayBar />
      <Status api={offers} />
      {offers.data && offers.data.length === 0 ? <T color={colors.muted}>{t('noOffers')}</T> : null}
      {(offers.data ?? []).map((o) => {
        const tone = STATUS_TONE[o.status] ?? STATUS_TONE.expired;
        return (
          <Card key={`${o.kind}-${o.event_id}`}>
            <T size={18} weight="700">{td(`kind_${o.kind}`, o.kind)}</T>
            <T size={15}>{formatIst(o.window_start, lang)} – {formatIst(o.window_end, lang, false)}</T>
            <T size={15} color={colors.muted}>{o.level_rs > 0 ? `${t('earn')} ₹${o.level_rs}` : t('appeal')}</T>
            <Pill label={td(`status_${o.status}`, o.status)} color={tone.fg} bg={tone.bg} />
          </Card>
        );
      })}
    </Screen>
  );
}

// Design tokens, from the LEO citizen app design (its OKLCH palette
// converted to sRGB hex). Warm paper background, deep green primary,
// solar amber accent; high contrast and large touch targets.
export const colors = {
  bg: '#F9F7F1',
  card: '#FFFFFF',
  text: '#121C23',
  sub: '#59656E',
  surface: '#EFEDE5', // muted fill: segmented controls, chips, bar tracks
  border: '#E1DED5',
  primary: '#095B46',
  onPrimary: '#F7FAF2',
  secondary: '#D6EFE3',
  onSecondary: '#003729',
  accent: '#FEEDC9',
  onAccent: '#61370D',
  solar: '#F5AE39',
  onSolar: '#472400',
  success: '#2C965D',
  successText: '#005E31',
  warning: '#EF852E',
  warningText: '#934400',
  danger: '#D73431',
};

/** `hex` with an alpha, e.g. tint(colors.success, 0.15) for soft fills. */
export function tint(hex: string, alpha: number): string {
  return hex + Math.round(alpha * 255).toString(16).padStart(2, '0').toUpperCase();
}

/** Font families loaded in the root layout. Kannada uses the system font
 *  (Plus Jakarta Sans has no Kannada glyphs); see `T` in components/ui. */
export const fonts = {
  400: 'PlusJakartaSans_400Regular',
  500: 'PlusJakartaSans_500Medium',
  600: 'PlusJakartaSans_600SemiBold',
  700: 'PlusJakartaSans_700Bold',
  800: 'PlusJakartaSans_800ExtraBold',
  mono600: 'JetBrainsMono_600SemiBold',
  mono700: 'JetBrainsMono_700Bold',
} as const;

export const space = { xs: 4, s: 8, m: 12, l: 16, xl: 24 };
export const radius = { s: 8, m: 12, l: 16, xl: 24, full: 999 };
export const minTouch = 48;

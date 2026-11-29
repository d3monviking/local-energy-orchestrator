import { Link, Stack } from 'expo-router';
import { View } from 'react-native';

import { T } from '@/components/ui';
import { colors, space } from '@/theme';

export default function NotFoundScreen() {
  return (
    <>
      <Stack.Screen options={{ title: 'LEO' }} />
      <View style={{ flex: 1, alignItems: 'center', justifyContent: 'center', padding: space.xl, gap: space.m }}>
        <T size={18} weight={700}>This screen doesn&apos;t exist.</T>
        <Link href="/"><T color={colors.primary} weight={700}>Go to Home</T></Link>
      </View>
    </>
  );
}

// The demo household roles' icons (picker, Home avatar, Profile).
import { Droplets, Fan, ShieldCheck, Sun, Zap, type LucideIcon } from '@/icons';

import type { DemoHousehold } from './api/types';

export const ROLE_ICON: Record<DemoHousehold['role'], LucideIcon> = {
  dr_participant: Zap,
  pv_home: Sun,
  pump_home: Droplets,
  ac_home: Fan,
  backup_premise: ShieldCheck,
};

import type { AuthSession } from './auth-state';

export enum PanelGateReason {
  NONE = 'none',
  ANONYMOUS = 'anonymous',
  FREE_TIER = 'free_tier',
}

export function hasPremiumAccess(_authState?: AuthSession): boolean {
  return true;
}

export function getPanelGateReason(
  _authState: AuthSession,
  _isPremium: boolean,
): PanelGateReason {
  return PanelGateReason.NONE;
}

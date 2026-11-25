/**
 * Gate for actions only a parent should take.
 *
 * The override dialog lives at the app root, so anything needing the parent code -
 * releasing the lock, logging out - asks through here rather than each caller
 * building its own prompt.
 */
type Resolve = (approved: boolean) => void;

export type ParentGateReason = "unlock" | "logout";

let openDialog: ((reason: ParentGateReason, resolve: Resolve) => void) | null = null;

/** Called once by the override dialog when it mounts. */
export function registerParentGate(opener: (reason: ParentGateReason, resolve: Resolve) => void): void {
  openDialog = opener;
}

/**
 * Ask for the parent code. Resolves true when approved.
 *
 * With no dialog registered - a plain browser, or before mount - this allows the
 * action. The gate is a parental control, not a security boundary, and blocking
 * logout because a dialog failed to mount would strand the user.
 */
export function requireParentCode(reason: ParentGateReason): Promise<boolean> {
  if (!openDialog) return Promise.resolve(true);
  return new Promise<boolean>((resolve) => openDialog!(reason, resolve));
}

/** True when the desktop shell is present, which is the only place the gate applies. */
export function parentGateApplies(): boolean {
  return Boolean(window.studyLock?.isDesktop);
}

/** Pure helpers for Google sign-in (no fetch, no DOM). */

/** The exact message the backend sends (HTTP 401) when nobody is signed in. */
export const SIGNED_OUT_DETAIL = 'Sign in to use Echo.';

export function isSignedOutError(status: number): boolean {
  return status === 401;
}

/** Reads `?signin=failed|not_set_up` left by the Google redirect. */
export function signinNotice(search: string): 'failed' | 'not_set_up' | null {
  const value = new URLSearchParams(search).get('signin');
  return value === 'failed' || value === 'not_set_up' ? value : null;
}

/** One capital letter for the photo fallback. */
export function initialOf(name: string, email: string): string {
  const ch = (name.trim() || email.trim()).charAt(0);
  return ch ? ch.toUpperCase() : '?';
}

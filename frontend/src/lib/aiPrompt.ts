/**
 * The one-time "Get the best reading quality" suggestion shown before uploading
 * a book without AI connected. No imports: `npm test` runs this file directly.
 */

export const SKIP_AI_UPLOAD_PROMPT_KEY = 'echo.skipAiUploadPrompt';

interface ReadableStorage {
  getItem(key: string): string | null;
}

/** Ask before the file picker? Not with AI connected, nor after "Don't ask again". */
export function shouldAskAiOnUpload(isAiConfigured: boolean, storage: ReadableStorage | null): boolean {
  if (isAiConfigured) return false;
  try {
    return storage?.getItem(SKIP_AI_UPLOAD_PROMPT_KEY) !== '1';
  } catch {
    return true; // storage blocked: asking again is the safe choice
  }
}

/** Remembers "Don't ask again". Failing to save only means the question comes back. */
export function rememberSkipAiUploadPrompt(storage: { setItem(key: string, value: string): void } | null): void {
  try {
    storage?.setItem(SKIP_AI_UPLOAD_PROMPT_KEY, '1');
  } catch {
    // Not saved; the suggestion shows again next time.
  }
}

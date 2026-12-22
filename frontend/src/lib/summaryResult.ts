/** A summary Claude could not make comes back with no text (and an error); it must not show as an empty summary
 * that cannot be made again (user found it, 2026-12-22). */
export const SUMMARY_FAILED = "The summary couldn't be made just now. Please try again in a little while.";

export function usableSummary<T extends { quick_summary?: string | null }>(res: T): T {
  if (!res || !res.quick_summary || !res.quick_summary.trim()) throw new Error(SUMMARY_FAILED);
  return res;
}

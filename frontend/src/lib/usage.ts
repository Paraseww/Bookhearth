/** Claude use by Echo for this reader (GET /api/settings/claude/usage), shown in plain words. */
export interface UsageTotals {
  calls: number;
  tokens: number;
  cache_read: number;
}

export interface ClaudeUsage {
  today: UsageTotals;
  week: UsageTotals;
  book: UsageTotals;
}

/** "3 calls, about 12k tokens"; "No Claude use yet" when nothing was used. */
export function usageLine(t: UsageTotals): string {
  if (!t.calls) return 'No Claude use yet';
  const n = t.tokens;
  const amount =
    n >= 1_000_000 ? `${(n / 1_000_000).toFixed(1)}M` : n >= 1000 ? `${Math.round(n / 1000)}k` : `${n}`;
  return `${t.calls} ${t.calls === 1 ? 'call' : 'calls'}, about ${amount} tokens`;
}

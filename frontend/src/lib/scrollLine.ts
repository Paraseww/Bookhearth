/** How far down the chapter the reader has scrolled, 0..1, for the top bar's gold line (user picked A, 2026-12-22). */
export function scrollShare(scrollTop: number, scrollHeight: number, viewHeight: number): number {
  const room = scrollHeight - viewHeight;
  if (!(room > 0)) return 0;
  return Math.min(1, Math.max(0, scrollTop / room));
}

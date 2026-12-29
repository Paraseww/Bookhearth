/**
 * Reporting a bad AI answer: the reader's own email program opens with the report in it, and they send it themselves
 * (user picked mockup A, 2026-12-29). Echo sends nothing.
 */
export const REPORT_EMAIL = 'echo.audiobooks@outlook.com';
export const REPORT_REASONS = ['It’s wrong or made up', 'It’s offensive or harmful', 'Something else'] as const;

/** Windows hands a link of about 2,080 letters to the email program at most. */
export const MAX_MAIL_LINK = 2000;

interface About {
  reason: string;
  book: string;
  chapter: string;
  ai: string;
}
interface Summary {
  quick_summary: string;
  key_takeaways?: string[] | null;
  discussion_question?: string | null;
}

export function reportText(about: About, summary: Summary): string {
  const points = (summary.key_takeaways ?? []).map((p) => `- ${p}`);
  return [
    `What's wrong: ${about.reason}`,
    `Book: ${about.book}`,
    `Chapter: ${about.chapter}`,
    `AI: ${about.ai}`,
    '',
    'The summary:',
    summary.quick_summary,
    ...points,
    ...(summary.discussion_question ? [summary.discussion_question] : []),
  ].join('\n');
}

/** The email, ready to send; a long summary is shortened to fit. */
export function mailLink(about: About, summary: Summary): string {
  const link = (body: string) =>
    `mailto:${REPORT_EMAIL}?subject=${encodeURIComponent('Booktold: a bad AI answer')}&body=${encodeURIComponent(body.replace(/\n/g, '\r\n'))}`;
  const letters = [...reportText(about, summary)]; // whole letters: an emoji is never cut in two
  if (link(letters.join('')).length <= MAX_MAIL_LINK) return link(letters.join(''));
  let fits = 0;
  let tooLong = letters.length;
  const short = (n: number) => link(`${letters.slice(0, n).join('').trimEnd()}… (shortened)`);
  while (tooLong - fits > 1) {
    const middle = (fits + tooLong) >> 1;
    if (short(middle).length <= MAX_MAIL_LINK) fits = middle;
    else tooLong = middle;
  }
  return short(fits);
}

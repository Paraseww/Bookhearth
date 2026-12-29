import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { MAX_MAIL_LINK, REPORT_EMAIL, REPORT_REASONS, mailLink, reportText } from '../src/lib/report.ts';

// Reporting a bad AI answer (user picked mockup A, 2026-12-29; the Microsoft Store asks for a way to do it).
const summary = { quick_summary: 'Alice follows a rabbit & falls.', key_takeaways: ['A “long” fall', '100% odd?'], discussion_question: 'Why?' };
const about = { reason: REPORT_REASONS[1], book: 'Alice', chapter: 'Chapter 1', ai: 'Claude' };
const read = (name: string) => readFileSync(new URL(`../src/${name}`, import.meta.url), 'utf8');
const bodyOf = (link: string) => decodeURIComponent(link.split('&body=')[1]).replace(/\r\n/g, '\n');

test('reports go to Bookhearth’s own address', () => {
  assert.equal(REPORT_EMAIL, 'bookhearth@outlook.com');
  assert.ok(mailLink(about, summary).startsWith(`mailto:${REPORT_EMAIL}?subject=`));
});

test('the report holds the reason, the place and the whole summary', () => {
  const text = reportText(about, summary);
  for (const part of [REPORT_REASONS[1], 'Alice', 'Chapter 1', 'Claude', summary.quick_summary, ...summary.key_takeaways, 'Why?']) {
    assert.ok(text.includes(part), part);
  }
});

test('the email arrives letter for letter', () => {
  const link = mailLink(about, summary);
  assert.ok(!link.includes('+'), 'mail programs show a plus as a plus');
  assert.equal(bodyOf(link), reportText(about, summary));
});

test('a long summary is shortened to what Windows passes on, never in the middle of a letter', () => {
  const long = { ...summary, key_takeaways: Array(80).fill('Ein “schöner” Satz 😀 with many words in it.') };
  const link = mailLink(about, long);
  assert.ok(link.length <= MAX_MAIL_LINK, String(link.length));
  assert.match(bodyOf(link), /\(shortened\)$/);
  assert.equal(reportText(about, long).split('schöner').length, 81, 'the copy keeps everything');
});

test('it stands under the summary, says it is AI, and sends nothing by itself', () => {
  const box = read('components/SummaryReport.tsx');
  assert.match(box, /Made by AI, so it can be wrong\./);
  assert.match(box, /Nothing is sent until you press Send/);
  assert.match(box, /target="_blank"/);
  assert.doesNotMatch(box, /fetch\(/);
  assert.match(read('components/ReaderNotesDrawer.tsx'), /<SummaryReport/);
});

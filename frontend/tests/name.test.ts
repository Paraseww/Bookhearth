import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync, readdirSync } from 'node:fs';

// The app is called Bookhearth (user's choice, 2026-12-29, after Booktold; "Echo" is Amazon's name). Comments may still say Echo.
const src = new URL('../src/', import.meta.url);
const withoutComments = (code: string) => code.replace(/\/\*[\s\S]*?\*\//g, '').replace(/(^|\s)\/\/.*$/gm, '$1');

test('no screen says the old name', () => {
  const files = readdirSync(src, { recursive: true }).map(String).filter((f) => /\.tsx?$/.test(f));
  assert.ok(files.length > 50);
  const old = files.flatMap((f) =>
    withoutComments(readFileSync(new URL(f.replaceAll('\\', '/'), src), 'utf8'))
      .split('\n')
      .filter((line) => /\b(Echo|ECHO|Booktold|BOOKTOLD)\b/.test(line))
      .map((line) => `${f}: ${line.trim()}`),
  );
  assert.deepEqual(old, []);
});

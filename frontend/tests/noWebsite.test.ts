import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync, readdirSync } from 'node:fs';
import { join } from 'node:path';

const SRC = join(import.meta.dirname, '..', 'src');
const files = (readdirSync(SRC, { recursive: true }) as string[]).filter((f) => /\.tsx?$/.test(f));

// Echo is a desktop app with one reader: no screen may ask for an Echo or Google account, or sign the reader out of
// Echo (it left them on a Google screen with no way back to the shelf, user 2026-12-23).
test('no screen signs in with Google or out of Echo', () => {
  assert.ok(files.length > 20);
  for (const f of files) {
    const text = readFileSync(join(SRC, f), 'utf-8');
    assert.doesNotMatch(text, /Sign in with Google|Sign out of Echo|\/api\/auth\//, f);
  }
});

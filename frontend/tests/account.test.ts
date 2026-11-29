import { test } from 'node:test';
import assert from 'node:assert/strict';
import { SIGNED_OUT_DETAIL, initialOf, isSignedOutError, signinNotice } from '../src/lib/account.ts';

test('SIGNED_OUT_DETAIL matches the backend message', () => {
  assert.equal(SIGNED_OUT_DETAIL, 'Sign in to use Echo.');
});

test('isSignedOutError is true only for 401', () => {
  assert.equal(isSignedOutError(401), true);
  for (const s of [403, 409, 500, 200]) assert.equal(isSignedOutError(s), false);
});

test('signinNotice reads the signin parameter', () => {
  assert.equal(signinNotice('?signin=failed'), 'failed');
  assert.equal(signinNotice('?signin=not_set_up'), 'not_set_up');
  assert.equal(signinNotice('?signin=x'), null);
  assert.equal(signinNotice(''), null);
  assert.equal(signinNotice('?other=1'), null);
});

test('initialOf uses the name, then the email, then a question mark', () => {
  assert.equal(initialOf('Para S', 'p@x'), 'P');
  assert.equal(initialOf('', 'q@x'), 'Q');
  assert.equal(initialOf('', ''), '?');
});

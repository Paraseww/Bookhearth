import { test } from 'node:test';
import assert from 'node:assert/strict';
import { blockText } from '../src/lib/epubHtml.ts';

test("an HTML block's plain text: tags gone, entities read, spaces tidy", () => {
  assert.equal(blockText('<p>The <em>Beagle</em> sailed &amp; turned &lt;west&gt;.</p>'), 'The Beagle sailed & turned <west>.');
  assert.equal(blockText('<p>Line one,<br/>line two.</p>'), 'Line one, line two.');
  assert.equal(blockText('<table><tr><th colspan="2">Who</th></tr><tr><td>a</td><td>b</td></tr></table>'), 'Who a b');
  assert.equal(blockText('<p>&quot;Hi,&quot; she said&#8212;&#x201C;go&#x201D;</p>'), '"Hi," she said—“go”');
});

test('a contents link names the chapter it opens', async () => {
  const { linkedChapter } = await import('../src/lib/epubHtml.ts');
  const chapters = [{ id: 'b_ch_1', index: 1 }, { id: 'b_ch_2', index: 2 }, { id: 'b_ch_3', index: 3 }];
  assert.deepEqual(linkedChapter('3', chapters), { id: 'b_ch_3', index: 3 });
  assert.equal(linkedChapter('9', chapters), null);
  assert.equal(linkedChapter('x', chapters), null);
  assert.equal(linkedChapter(null, chapters), null);
});

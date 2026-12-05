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

test("an EPUB chapter is loaded once more for its own HTML, even when its text came with the book", async () => {
  const { needsChapterText } = await import('../src/lib/epubHtml.ts');
  const epub = { format: 'epub' };
  assert.equal(needsChapterText({ enhanced_layout_text: 'text' }, epub), true); // HTML not asked for yet
  assert.equal(needsChapterText({ enhanced_layout_text: 'text', html_blocks: ['<p>a</p>'] }, epub), false);
  // The book listing sends html_blocks: null for every chapter: not asked yet. An empty list means asked, none.
  assert.equal(needsChapterText({ enhanced_layout_text: 'text', html_blocks: null }, epub), true);
  assert.equal(needsChapterText({ enhanced_layout_text: 'text', html_blocks: [] }, epub), false);
  assert.equal(needsChapterText({ enhanced_layout_text: 'text' }, { format: 'pdf' }), false);
  assert.equal(needsChapterText({ enhanced_layout_text: '' }, { format: 'pdf' }), true);
  assert.equal(needsChapterText(null, epub), false);
});

test('a contents link to a section names the block to scroll to', async () => {
  const { linkTarget } = await import('../src/lib/epubHtml.ts');
  const chapters = [{ id: 'b_ch_1', index: 1 }, { id: 'b_ch_8', index: 8 }];
  assert.deepEqual(linkTarget('8', '20', chapters), { chapter: { id: 'b_ch_8', index: 8 }, block: 20 });
  assert.deepEqual(linkTarget('8', null, chapters), { chapter: { id: 'b_ch_8', index: 8 }, block: null });
  assert.deepEqual(linkTarget('8', 'x', chapters), { chapter: { id: 'b_ch_8', index: 8 }, block: null });
  assert.equal(linkTarget('9', '3', chapters), null);
});

test('an unchanged block keeps the very same HTML object, so React never rewrites it (it would drop a selection)', async () => {
  const { htmlProp } = await import('../src/lib/epubHtml.ts');
  const cache = new Map<string, { __html: string }>();
  const a = htmlProp(cache, '<p>One</p>');
  assert.equal(htmlProp(cache, '<p>One</p>'), a);
  assert.deepEqual(a, { __html: '<p>One</p>' });
  assert.notEqual(htmlProp(cache, '<p>Two</p>'), a);
});

// Writes the page-background doodle tiles (public/doodles-<theme>.svg): Echo's own reading doodles, line art, in each
// theme's page tone (user's pick "B, big soft doodles", 2026-12-01). Seeded, so the output is the same every run.
// Run: node scripts/make-doodles.mjs
import { writeFileSync, mkdirSync } from 'node:fs';

const TONES = { cream: '#E4D8BF', sepia: '#DCCCAA', dark: '#1E2024' };
const TILE = 420;
const COUNT = 16;
const MIN_SIZE = 56;
const MAX_SIZE = 80;
const SEED = 11;

// Each doodle is drawn in a 24x24 box.
const DOODLES = {
  book: '<path d="M3 5c3-1 6-1 9 1c3-2 6-2 9-1v14c-3-1-6-1-9 1c-3-2-6-2-9-1z"/><path d="M12 6v14"/>',
  closed: '<rect x="5" y="3" width="13" height="18" rx="1.5"/><path d="M8 3v18M11 8h5M11 11h4"/>',
  phones: '<path d="M4 14v-2a8 8 0 0 1 16 0v2"/><rect x="3" y="14" width="4" height="6" rx="1.5"/><rect x="17" y="14" width="4" height="6" rx="1.5"/>',
  cup: '<path d="M5 9h11v6a5 5 0 0 1-5 5h-1a5 5 0 0 1-5-5z"/><path d="M16 11h2a2.5 2.5 0 0 1 0 5h-2"/><path d="M9 3c-1 1.5 1 2.5 0 4M12.5 3c-1 1.5 1 2.5 0 4"/>',
  glasses: '<circle cx="7" cy="14" r="4"/><circle cx="17" cy="14" r="4"/><path d="M11 13.5c.7-.6 1.3-.6 2 0M3 13l-1-4M21 13l1-4"/>',
  leaf: '<path d="M5 19C5 10 11 5 20 4c-1 9-6 15-15 15z"/><path d="M5 19L14 10"/>',
  wave: '<path d="M3 12h2M7 8v8M11 5v14M15 9v6M19 11v2"/>',
  star: '<path d="M12 3l2.6 5.6 6 .7-4.5 4.1 1.2 6-5.3-3-5.3 3 1.2-6-4.5-4.1 6-.7z"/>',
  moon: '<path d="M16 4a8 8 0 1 0 4 12a7 7 0 0 1-4-12z"/>',
  note: '<path d="M9 18V6l10-2v12"/><circle cx="7" cy="18" r="2"/><circle cx="17" cy="16" r="2"/>',
  pencil: '<path d="M4 20l1-4L16 5l3 3L8 19z"/><path d="M14 7l3 3"/>',
  quote: '<path d="M5 17c0-5 2-8 6-9M13 17c0-5 2-8 6-9"/><circle cx="7" cy="16" r="2"/><circle cx="15" cy="16" r="2"/>',
};
const NAMES = Object.keys(DOODLES);

/** One doodle per cell of a square grid, nudged and turned a little, so the tile looks scattered but evenly spread. */
function layout() {
  let s = SEED;
  const rnd = () => (s = (s * 16807) % 2147483647) / 2147483647;
  const cols = Math.ceil(Math.sqrt(COUNT));
  const cell = TILE / cols;
  return Array.from({ length: COUNT }, (_, i) => {
    const x = (i % cols + 0.2 + rnd() * 0.6) * cell;
    const y = (Math.floor(i / cols) + 0.2 + rnd() * 0.6) * cell;
    const name = NAMES[(i * 5 + Math.floor(rnd() * 3)) % NAMES.length];
    const size = MIN_SIZE + rnd() * (MAX_SIZE - MIN_SIZE);
    return { name, x, y, size, turn: rnd() * 50 - 25 };
  });
}

function tile(tone) {
  const items = layout().map(({ name, x, y, size, turn }) => {
    const sc = size / 24;
    return `<g transform="translate(${x.toFixed(1)} ${y.toFixed(1)}) rotate(${turn.toFixed(0)}) scale(${sc.toFixed(2)}) translate(-12 -12)" `
      + `fill="none" stroke="${tone}" stroke-width="${(1.1 / sc).toFixed(3)}" stroke-linecap="round" stroke-linejoin="round">${DOODLES[name]}</g>`;
  }).join('');
  return `<svg xmlns="http://www.w3.org/2000/svg" width="${TILE}" height="${TILE}" viewBox="0 0 ${TILE} ${TILE}">${items}</svg>\n`;
}

const out = new URL('../public/', import.meta.url);
mkdirSync(out, { recursive: true });
for (const [theme, tone] of Object.entries(TONES)) writeFileSync(new URL(`doodles-${theme}.svg`, out), tile(tone));

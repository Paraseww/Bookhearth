import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readdirSync, readFileSync, statSync } from 'node:fs'
import { join } from 'node:path'

// The desktop app must show every page without the internet: fonts and styles ship with the app.
const SRC = join(import.meta.dirname, '..', 'src')

function files(dir: string): string[] {
  return readdirSync(dir).flatMap((name) => {
    const p = join(dir, name)
    return statSync(p).isDirectory() ? files(p) : /\.(tsx?|css)$/.test(name) ? [p] : []
  })
}

const REMOTE_LOADS: RegExp[] = [
  /@import\s+url\(\s*['"]?https?:/i,
  /url\(\s*['"]?https?:/i,
  /<link[^>]+href=["']https?:/i,
  /fonts\.(googleapis|gstatic)\.com/i,
]

test('no page code loads fonts or styles from the internet', () => {
  const found = files(SRC).flatMap((f) =>
    REMOTE_LOADS.filter((re) => re.test(readFileSync(f, 'utf8'))).map((re) => `${f}: ${re}`),
  )
  assert.deepEqual(found, [])
})

test('Gentium Book ships with the app; Lora and Inter do not', () => {
  const css = readFileSync(join(SRC, 'app', 'globals.css'), 'utf8')
  assert.ok(css.includes("@import './fonts.css'"))
  const fonts = readFileSync(join(SRC, 'app', 'fonts.css'), 'utf8')
  for (const face of ['latin-400-normal', 'latin-400-italic', 'latin-700-normal', 'latin-700-italic']) {
    assert.ok(fonts.includes(`gentium-book-plus-${face}.woff2`), face)
  }
  // Every face is scaled the same, or letters of one word could come out in two sizes.
  const faces = fonts.split('@font-face').slice(1)
  assert.ok(faces.every((f) => f.includes('size-adjust: 110%;') && f.includes('ascent-override: 91.5%;')))
  assert.ok(!css.includes('@fontsource/inter'), 'globals.css still imports Inter')
  const pkg = readFileSync(join(SRC, '..', 'package.json'), 'utf8')
  assert.ok(!pkg.includes('@fontsource/inter'), 'package.json still lists Inter')
  assert.ok(!pkg.includes('@fontsource/lora'), 'package.json still lists Lora')
})

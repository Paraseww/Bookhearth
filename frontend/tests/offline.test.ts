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

test('Lora ships with the app and Inter does not', () => {
  const css = readFileSync(join(SRC, 'app', 'globals.css'), 'utf8')
  for (const font of ['@fontsource/lora/400.css', '@fontsource/lora/600.css', '@fontsource/lora/700.css',
    '@fontsource/lora/400-italic.css', '@fontsource/lora/700-italic.css']) {
    assert.ok(css.includes(`@import '${font}'`), font)
  }
  assert.ok(!css.includes('@fontsource/inter'), 'globals.css still imports Inter')
  const pkg = readFileSync(join(SRC, '..', 'package.json'), 'utf8')
  assert.ok(!pkg.includes('@fontsource/inter'), 'package.json still lists Inter')
})

import assert from 'node:assert/strict'
import { test } from 'node:test'
import { createRequire } from 'node:module'
import { mkdtemp, mkdir, writeFile, rm } from 'node:fs/promises'
import { tmpdir } from 'node:os'
import path from 'node:path'
import { fileURLToPath } from 'node:url'
import { spawnSync } from 'node:child_process'

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..')

for (const app of ['frontend', 'planner', 'investigations']) {
  test(`${app}: minimatch callers cannot poison another caller's cached match`, () => {
    const require = createRequire(path.join(root, app, 'package.json'))
    const fromBeautify = createRequire(require.resolve('js-beautify'))
    const callers = [require.resolve('editorconfig'), fromBeautify.resolve('glob')]
    if (app === 'frontend') callers.push(require.resolve('@vue/language-core'))
    for (const caller of callers) {
      const fromCaller = createRequire(caller)
      const { minimatch } = fromCaller('minimatch')
      const pattern = `verto-${path.basename(caller)}-cache.txt`
      minimatch(pattern.toUpperCase(), pattern, JSON.parse('{"__proto__":{"nocase":true}}'))
      assert.equal(minimatch(pattern.toUpperCase(), pattern), false, caller)
      assert.equal(minimatch(pattern.toUpperCase(), pattern, { nocase: true }), true, caller)
      assert.equal(minimatch(pattern.toUpperCase(), pattern), false, caller)

      // Bound the reported 64 KB wildcard compile in a child process so a
      // vulnerable version fails without hanging the complete CI test runner.
      const compile = spawnSync(process.execPath, ['-e', `
        const assert = require('node:assert/strict')
        const { Minimatch } = require(process.argv[1])
        const pattern = Array(32767).fill('*').join('/')
        const matcher = new Minimatch(pattern, { optimizationLevel: 2 })
        assert.equal(matcher.set.length, 1)
        assert.equal(matcher.set[0].length, 32767)
      `, fromCaller.resolve('minimatch')], { timeout: 5000, encoding: 'utf8' })
      assert.ifError(compile.error)
      assert.equal(compile.status, 0, compile.stderr)
    }
  })

  test(`${app}: glob rejects excessive ignore-pattern expansion`, () => {
    const require = createRequire(path.join(root, app, 'package.json'))
    const callers = [require.resolve('js-beautify')]
    if (app === 'frontend') callers.push(require.resolve('workbox-build'))
    const payload = Array.from({ length: 14 }, (_, i) => `**/../x${i}/y${i}`).join('/')
    for (const caller of callers) {
      const { globSync } = createRequire(caller)('glob')
      assert.throws(() => globSync('*', {
        cwd: root, ignore: [payload], platform: 'posix',
      }), /too many patterns/, caller)
    }
  })

  test(`${app}: EditorConfig and js-beautify retain glob matching with the new majors`, async () => {
    const require = createRequire(path.join(root, app, 'package.json'))
    const fromEditorconfig = createRequire(require.resolve('editorconfig'))
    const fromBeautify = createRequire(require.resolve('js-beautify'))
    const { Minimatch } = fromEditorconfig('minimatch')
    assert.equal(new Minimatch('**/*.{js,ts}').match('src/example.ts'), true)
    assert.equal(new Minimatch('**/*.{js,ts}').match('src/example.css'), false)
    const folder = await mkdtemp(path.join(tmpdir(), 'verto-glob-compat-'))
    try {
      await mkdir(path.join(folder, 'src'))
      await writeFile(path.join(folder, '.editorconfig'), 'root = true\n[*.{js,ts}]\nindent_style = space\nindent_size = 2\n[*.css]\nindent_size = 4\n')
      await writeFile(path.join(folder, 'src', 'example.ts'), 'const x = 1;')
      await writeFile(path.join(folder, 'src', 'style.css'), 'body{}')
      const { globSync } = fromBeautify('glob')
      assert.deepEqual(globSync('**/*.{js,ts}', { cwd: folder }), ['src/example.ts'])
      assert.deepEqual(globSync('**/*', { cwd: folder, ignore: ['**/*.css'], nodir: true }), ['src/example.ts'])
      const config = await require('editorconfig').parse(path.join(folder, 'src', 'example.ts'))
      assert.equal(config.indent_style, 'space')
      assert.equal(config.indent_size, 2)
      assert.equal(require('js-beautify').js('const x={a:1};', { indent_size: config.indent_size }), 'const x = {\n  a: 1\n};')
    } finally {
      await rm(folder, { recursive: true, force: true })
    }
  })
}

test('Mermaid converter retains Nano ID ESM imports and custom-length IDs', async () => {
  const require = createRequire(path.join(root, 'package.json'))
  const fromConverter = createRequire(require.resolve('@excalidraw/mermaid-to-excalidraw'))
  const { nanoid } = await import(fromConverter.resolve('nanoid'))
  const ids = Array.from({ length: 64 }, () => nanoid(32))
  assert.equal(new Set(ids).size, 64)
  assert.ok(ids.every(id => /^[A-Za-z0-9_-]{32}$/.test(id)))
})

test('Vue language tooling retains minimatch attribute matching', () => {
  const require = createRequire(path.join(root, 'frontend/package.json'))
  const fromCore = createRequire(require.resolve('@vue/language-core'))
  const { minimatch } = fromCore('minimatch')
  assert.equal(minimatch('data-project', 'data-*'), true)
  assert.equal(minimatch('aria-label', 'data-*'), false)
})

test('cross-env uses cross-spawn with safe Windows argument boundaries', () => {
  const require = createRequire(path.join(root, 'package.json'))
  const fromExcalidraw = createRequire(require.resolve('@excalidraw/excalidraw'))
  const fromCrossEnv = createRequire(fromExcalidraw.resolve('cross-env'))
  const fromSpawn = createRequire(fromCrossEnv.resolve('cross-spawn'))
  const escape = fromSpawn('./lib/util/escape')
  const injection = 'x' + '\\'.repeat(2) + '" --evil'
  const trailing = 'C:\\some\\dir' + '\\'.repeat(2)
  // Expected Windows CRT/cmd quoting for the advisory's quote and trailing-path
  // cases. Checking the real helpers works on Linux without faking a Windows OS.
  assert.equal(escape.argument(injection), '^"x' + '\\'.repeat(5) + '^"^ --evil^"')
  assert.equal(escape.argument(trailing), '^"C:\\some\\dir' + '\\'.repeat(4) + '^"')
  assert.equal(escape.batchArgument(injection), '"x' + '\\'.repeat(4) + '"" --evil"')
  assert.equal(escape.batchArgument(trailing), '"C:\\some\\dir' + '\\'.repeat(4) + '"')
  const child = fromCrossEnv('cross-spawn').sync(process.execPath, [
    '-e', 'process.stdout.write(JSON.stringify(process.argv.slice(1)))', injection, trailing,
  ], { encoding: 'utf8' })
  assert.equal(child.status, 0, child.stderr)
  assert.deepEqual(JSON.parse(child.stdout), [injection, trailing])
})

test('Workbox minification omits original source contents when requested', async () => {
  const require = createRequire(path.join(root, 'frontend/package.json'))
  const fromWorkbox = createRequire(require.resolve('workbox-build'))
  const fromPlugin = createRequire(fromWorkbox.resolve('@rollup/plugin-terser'))
  const { minify } = await import(fromPlugin.resolve('terser'))
  const result = await minify('console.log(42);', {
    sourceMap: {
      content: {
        version: 3, file: 'input.js', names: [], mappings: 'AAAA',
        sources: ['private-source.js'], sourcesContent: ['/* private build source */ console.log(42);'],
      },
      includeSources: false,
      asObject: true,
    },
  })
  assert.ok(result.code.includes('42'))
  assert.ok(result.map.sources.includes('private-source.js'))
  assert.equal('sourcesContent' in result.map, false)
})

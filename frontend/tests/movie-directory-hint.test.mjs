import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { test } from 'node:test'
import { runInNewContext } from 'node:vm'
import ts from 'typescript'
import * as vue from 'vue'

const source = readFileSync(new URL('../src/features/drama/editor/useSavePath.ts', import.meta.url), 'utf8')
const { outputText } = ts.transpileModule(source, {
  compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022 },
})

async function hint(type, detail, taskname = 'Title') {
  const exports = {}
  const deps = { fetchTMDBDetail: async () => ({ data: detail }) }
  runInNewContext(outputText, { ...vue, exports, require: () => deps, onBeforeUnmount() {} })
  const state = { taskname, tmdb_id: 42, tmdb_media_type: type }
  const paths = exports.useSavePath(state, { modelValue: true }, vue.ref(false))
  await paths.loadHint()
  return paths.hint.value
}

test('movie hints use the release year without a season folder', async () => {
  const movie = { release_date: '2024-04-02' }
  assert.equal(await hint('movie', movie), 'Title(2024)')
  assert.equal(await hint('movie', movie, 'Title(2024)'), 'Title(2024)')
  assert.equal(await hint('movie', {}), 'Title')
  assert.equal(await hint('movie', null), 'Title')
})

test('TV hints keep using the selected season and its year', async () => {
  const series = { first_air_date: '2019-01-01', seasons: [{ season_number: 2, air_date: '2021-01-01' }] }
  assert.equal(await hint('tv', series), 'Title(2021)/Season 2')
})

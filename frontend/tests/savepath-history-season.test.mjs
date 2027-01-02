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

async function suggest(path, current = '') {
  const deps = {
    fetchTasks: async () => [{ taskname: 'Show (A)', savepath: path, tmdb_media_type: 'tv' }],
    categoryFromTmdb: () => '电视剧',
    driveTypeForAccountName: () => 'baidu',
    normalizeCloud189ShareUrl: () => null,
  }
  const exports = {}
  let timer
  runInNewContext(outputText, {
    ...vue, exports, require: () => deps, onBeforeUnmount() {}, setTimeout(fn) { timer = fn },
  })
  const state = vue.reactive({ taskname: 'New', savepath: current, shareurl: '', account_choice: 'mock' })
  exports.useSavePath(state, { modelValue: true, accounts: [] }, vue.ref(false)).watchAutoFill()
  state.shareurl = 'offline'
  await vue.nextTick()
  await timer()
  return state.savepath
}

test('season suffix is removed only for the previous title', async () => {
  for (const suffix of ['Season 1', 'S01', 'Season 12']) {
    assert.equal(await suggest(`/home/电视剧/Show (A)(2020)/${suffix}`), '/home/电视剧/New')
  }
  assert.equal(await suggest('/home/Show (A)/Season 2'), '/home/电视剧/New')
  assert.equal(await suggest('/home/Show (A)(2020)'), '/home/电视剧/New')
})

test('custom and manually entered paths are retained', async () => {
  assert.equal(await suggest('/home/archive/S01'), '/home/archive/S01/电视剧/New')
  assert.equal(await suggest('/home/S01', '/custom'), '/custom')
})

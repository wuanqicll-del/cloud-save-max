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

async function suggest(path, current = '', category = '电视剧', mediaType = 'tv') {
  const deps = {
    fetchTasks: async () => [{ taskname: 'Show (A)', savepath: path, tmdb_media_type: mediaType }],
    categoryFromTmdb: () => category,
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

test('a different category starts beside the previous category', async () => {
  assert.equal(await suggest('/home/电视剧/Show (A)(2020)/Season 1', '', '电影'), '/home/电影/New')
  assert.equal(await suggest('/电影/Show (A)', '', '电视剧', 'movie'), '/电视剧/New')
  assert.equal(await suggest('/home/动漫/Show (A)/S02', '', '综艺'), '/home/综艺/New')
})

test('category fallback requires an exact category and previous title', async () => {
  assert.equal(await suggest('/home/电视剧收藏/Show (A)', '', '电影'), '/home/电视剧收藏/电影/New')
  assert.equal(await suggest('/home/电视剧/精选/Show (A)', '', '电影'), '/home/电视剧/精选/电影/New')
  assert.equal(await suggest('/home/电视剧', '', '电影'), '/home/电视剧/电影/New')
})

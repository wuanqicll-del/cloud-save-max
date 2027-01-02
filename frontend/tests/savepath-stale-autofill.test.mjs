import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { test } from 'node:test'
import { setImmediate as flush } from 'node:timers/promises'
import { runInNewContext } from 'node:vm'
import ts from 'typescript'
import * as vue from 'vue'

const source = readFileSync(new URL('../src/features/drama/editor/useSavePath.ts', import.meta.url), 'utf8')
const { outputText } = ts.transpileModule(source, {
  compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022 },
})

const tasks = ['baidu', 'quark'].map(account_name => ({
  account_name, taskname: 'Old', savepath: `/${account_name}/电视剧/Old`, tmdb_media_type: 'tv',
}))
const detail = year => ({ data: { first_air_date: `${year}-01-01` } })

function edit(fetchTMDBDetail, fetchTasks = async () => tasks) {
  const deps = {
    fetchTasks, fetchTMDBDetail, categoryFromTmdb: () => '电视剧',
    driveTypeForAccountName: (_, name) => name, normalizeCloud189ShareUrl: () => null,
  }
  const exports = {}
  let timer
  runInNewContext(outputText, {
    ...vue, exports, require: () => deps, onBeforeUnmount() {},
    setTimeout(fn) { timer = fn; return fn }, clearTimeout(fn) { if (timer === fn) timer = null },
  })
  const state = vue.reactive({
    taskname: 'New', tmdb_id: 1, tmdb_media_type: 'tv', account_choice: 'baidu', savepath: '', shareurl: '',
  })
  const props = vue.reactive({ modelValue: true, accounts: [] })
  const api = exports.useSavePath(state, props, vue.ref(false))
  api.watchAutoFill()
  state.shareurl = 'offline'
  async function run() {
    await vue.nextTick()
    timer()
    timer = null
    await flush()
  }
  return { state, props, api, run }
}

for (const [action, change, expected] of [
  ['editing the path', ({ state }) => { state.savepath = '/manual' }, '/manual'],
  ['clearing the link', ({ state }) => { state.shareurl = '' }, ''],
  ['closing the form', ({ props }) => { props.modelValue = false }, ''],
  ['resetting the form', ({ api }) => api.resetSavePath(), ''],
]) {
  test(`${action} invalidates pending autofill`, async () => {
    const pending = Promise.withResolvers()
    const editor = edit(() => pending.promise)
    await editor.run()
    change(editor)
    pending.resolve(detail(2024))
    await flush()
    assert.equal(editor.state.savepath, expected)
  })
}

test('a late response cannot apply the previous year to a new selection', async () => {
  const old = Promise.withResolvers()
  const { state, run } = edit(async (_, id) => id === 1 ? old.promise : detail(2024))
  await run()
  state.taskname = 'Next'
  state.tmdb_id = 2
  await run()
  assert.equal(state.savepath, '/baidu/电视剧/Next(2024)')
  old.resolve(detail(2012))
  await flush()
  assert.equal(state.savepath, '/baidu/电视剧/Next(2024)')
  state.taskname = 'Renamed'
  await run()
  assert.equal(state.savepath, '/baidu/电视剧/Renamed(2024)')
})

test('switching accounts waits for the same pending task list', async () => {
  const pending = Promise.withResolvers()
  let calls = 0
  const { state, run } = edit(async () => detail(2024), () => { calls++; return pending.promise })
  await run()
  state.account_choice = 'quark'
  await run()
  pending.resolve(tasks)
  await flush()
  assert.equal(calls, 1)
  assert.equal(state.savepath, '/quark/电视剧/New(2024)')
})

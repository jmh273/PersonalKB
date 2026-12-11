// 守門:app-shell-layout 調整外殼時,既有 data-testid 不得被改名或移除。
// 盲區:只證明字串仍在原始碼中,不證明元素有渲染、不證明行為(行為由各頁測試負責);
// 它讀原始碼文字、不在 import graph 上,`vitest related` 不會選到它,動到這八個檔就要另外跑它。
import { readFileSync } from 'node:fs'
import { dirname, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'
import { describe, expect, it } from 'vitest'

// 以字串形式的 import.meta.url 換算路徑(jsdom 環境下 new URL 會是 jsdom 的實作,換算出錯路徑)
function read(file: string): string {
  return readFileSync(resolve(dirname(fileURLToPath(import.meta.url)), '../../src', file), 'utf8')
}

function ids(names: string[]): string[] {
  return names.map((n) => `data-testid="${n}"`)
}

const cases: Record<string, string[]> = {
  'App.vue': ids(['nav-library', 'nav-ask', 'nav-settings']),
  'views/LibraryView.vue': ids(['error', 'import-documents-link', 'import-link', 'index-error']),
  'views/ImportView.vue': [
    ...ids([
      'category-select',
      'error',
      'group-check',
      'group-update',
      'hint',
      'import-btn',
      'new-category',
      'path-input',
      'read-btn',
      'result-error',
      'result-title',
      'status',
      'to-documents',
    ]),
    ':data-testid="`group-${group.prefix}`"',
    ':data-testid="`result-${result.prefix}`"',
  ],
  'views/DocumentImportView.vue': [
    ...ids([
      'category-select',
      'error',
      'file-check',
      'file-update',
      'hint',
      'import-btn',
      'new-category',
      'path-input',
      'read-btn',
      'result-error',
      'result-warning',
      'status',
    ]),
    ':data-testid="`file-${file.name}`"',
    ':data-testid="`result-${result.name}`"',
  ],
  'views/AskView.vue': [
    ...ids([
      'blocked',
      'cost',
      'cost-toggle',
      'error',
      'excluded',
      'need-category',
      'not-found',
      'question',
      'scope-all',
      'scope-some',
      'submit',
    ]),
    ':data-testid="`scope-category-${category.id}`"',
  ],
  'views/SettingsView.vue': [
    ...ids([
      'embedding-model',
      'error',
      'index-global',
      'index-progress',
      'kb-input',
      'kb-path',
      'kb-save',
      'kb-source',
      'key-clear',
      'key-input',
      'key-save',
      'key-state',
      'models-save',
      'price-add',
      'price-stale',
      'prices-save',
      'rebuild',
      'text-model',
      'usage',
      'usage-cost',
      'usage-total',
    ]),
    ':data-testid="`price-remove-${i}`"',
    ':data-testid="`price-row-${i}`"',
    ':data-testid="`usage-${section}-${group.key}`"',
  ],
  'views/PlayerView.vue': ids([
    'audio',
    'back5',
    'category-select',
    'delete-btn',
    'error',
    'forward5',
    'rate',
    'return-btn',
    'tag-untimed',
    'title',
    'title-menu',
  ]),
  'views/DocumentView.vue': ids([
    'category-select',
    'delete-btn',
    'error',
    'line',
    'open-original',
    'page-break',
    'title',
    'title-menu',
  ]),
}

describe('既有 data-testid 仍在原始碼中', () => {
  for (const [file, expected] of Object.entries(cases)) {
    it(file, () => {
      const src = read(file)
      const missing = expected.filter((s) => !src.includes(s))
      expect(missing).toEqual([])
    })
  }
})

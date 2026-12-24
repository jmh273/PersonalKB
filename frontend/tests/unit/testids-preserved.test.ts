// 守門:app-shell-layout 調整外殼時,既有 data-testid 不得被改名或移除。
// 盲區:只證明字串仍在原始碼中,不證明元素有渲染、不證明行為(行為由各頁測試負責);
// 它讀原始碼文字、不在 import graph 上,`vitest related` 不會選到它,動到這十一個檔就要另外跑它。
// concept-graph-section 追加:概念圖七個 testid 自 CategoryManager 移除(D9),新增 Breadcrumb、ConceptGraphView、GraphsView、GraphImportView 條目與反向案例。
// knowledge-graph 追加:LibraryView 的 concept-graph-link 與 CategoryManager 的 graph-* 概念圖動作 testid(只增不減)。
// graph-row-menu 追加:GraphsView 的 graph-menu-<id>(只增不減)。
// 另有反向案例:匯入頁與資料頁的 CategoryList 的原始碼不得再含 new-category / addCategory,
// 證明「臨時新增分類」功能是真的移除,而不是剛好沒被掃到。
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
  'components/CategoryList.vue': [...ids(['category-all']), ':data-testid="`category-${category.id}`"'],
  'components/CategoryManager.vue': [
    ...ids(['add-category', 'delete-btn', 'error', 'new-category', 'rename-btn', 'rename-commit', 'rename-input']),
    ':data-testid="`category-${category.id}`"',
    // concept-graph-section D9:概念圖七個 testid 隨功能搬家,從這裡移除(唯一允許的刪減)
  ],
  // ask-layout-scroll D6:外殼新增 app-shell
  'App.vue': ids(['app-shell', 'app-version', 'nav-library', 'nav-ask', 'nav-graph', 'nav-settings']),
  // ask-layout-scroll D6:對話清單的既有與新增(conversation-items)testid
  'components/ConversationList.vue': [
    ...ids([
      'new-conversation',
      'conversation-search',
      'conversation-error',
      'conversation-action-error',
      'list-empty',
      'rename-input',
      'rename-error',
      'conversation-items',
    ]),
    ':data-testid="`conversation-${item.id}`"',
    ':data-testid="`conversation-pick-${item.id}`"',
    ':data-testid="`conversation-rename-${item.id}`"',
    ':data-testid="`conversation-delete-${item.id}`"',
  ],
  'views/LibraryView.vue': ids([
    'concept-graph-link',
    'error',
    'import-documents-link',
    'import-graph-link',
    'import-link',
    'index-error',
    'manage-categories-link',
  ]),
  // concept-graph-section D9:新增的元件與頁面
  'components/Breadcrumb.vue': ids(['breadcrumb', 'breadcrumb-library', 'breadcrumb-graphs', 'breadcrumb-current']),
  'views/ConceptGraphView.vue': ids([
    'graph-heading',
    'graph-title',
    'graph-loading',
    'graph-empty',
    'graph-import-link',
    'graph-error',
    'graph-layout',
    'graph-back',
    'graph-switch',
  ]),
  'views/GraphsView.vue': [
    ...ids([
      'graphs-import-link',
      'graphs-loading',
      'graphs-empty',
      'graphs-empty-import',
      'graphs-table',
      'error',
    ]),
    ':data-testid="`graph-row-${g.category_id}`"',
    ':data-testid="`graph-view-${g.category_id}`"',
    ':data-testid="`graph-reimport-${g.category_id}`"',
    ':data-testid="`graph-delete-${g.category_id}`"',
    ':data-testid="`graph-status-${g.category_id}`"',
    ':data-testid="`graph-menu-${g.category_id}`"',
  ],
  'views/GraphImportView.vue': ids([
    'page-title',
    'page-desc',
    'graph-file-input',
    'category-select',
    'category-note',
    'category-settings-link',
    'import-btn',
    'graph-result',
    'graph-view-link',
    'error',
  ]),
  // import-source-picker D6:path-input、read-btn 自兩個匯入頁搬到這個共用元件(沒有消失)
  'components/SourcePicker.vue': ids(['path-input', 'read-btn']),
  'views/ImportView.vue': [
    ...ids([
      'category-note',
      'category-select',
      'category-settings-link',
      'error',
      'group-check',
      'group-update',
      'hint',
      'import-btn',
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
      'category-note',
      'category-select',
      'category-settings-link',
      'error',
      'file-check',
      'file-update',
      'hint',
      'import-btn',
      'result-error',
      'result-warning',
      'status',
    ]),
    ':data-testid="`file-${file.name}`"',
    ':data-testid="`result-${result.name}`"',
  ],
  'views/AskView.vue': [
    ...ids([
      'error',
      'need-category',
      'question',
      'scope-all',
      'scope-some',
      'submit',
    ]),
    ':data-testid="`scope-category-${category.id}`"',
  ],
  // ask-conversations D11:這五個從 AskView 搬到每一輪的元件
  'components/ConversationTurn.vue': ids(['blocked', 'cost', 'cost-toggle', 'excluded', 'not-found']),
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
      'panel-ai',
      'panel-categories',
      'panel-components',
      'panel-kb',
      'panel-usage',
      'price-add',
      'price-stale',
      'prices-save',
      'rebuild',
      'settings-tabs',
      'text-model',
      'usage',
      'usage-cost',
      'usage-empty',
      'usage-total',
    ]),
    ':data-testid="`tab-${t.id}`"',
    ':data-testid="`price-remove-${i}`"',
    ':data-testid="`price-row-${i}`"',
    ':data-testid="`usage-${section}-${group.key}`"',
  ],
  // ocr-component:元件頁籤
  'components/ComponentsPanel.vue': [
    ...ids([
      'components-error',
      'component-action',
      'component-cancel',
      'component-error',
      'component-installing',
      'component-progress',
      'component-reason',
      'component-remove',
      'component-size',
      'component-version',
    ]),
    ':data-testid="`component-${item.id}`"',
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

describe('已移除的功能不得回來', () => {
  for (const file of [
    'views/ImportView.vue',
    'views/DocumentImportView.vue',
    'components/CategoryList.vue',
    'views/GraphImportView.vue',
  ]) {
    it(`${file} 沒有 new-category 與 addCategory`, () => {
      const src = read(file)
      expect(src).not.toContain('data-testid="new-category"')
      expect(src).not.toContain('addCategory')
    })
  }
})

// concept-graph-section D9:概念圖的匯入與刪除搬到新頁面,設定頁的分類維護不得再含它們(證明是真的移除)。
describe('概念圖動作已從設定頁分類維護移除', () => {
  it.each(['importGraph', 'deleteGraph', 'graph-file-input'])('CategoryManager.vue 不含 %s', (needle) => {
    expect(read('components/CategoryManager.vue')).not.toContain(needle)
  })
})

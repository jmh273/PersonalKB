import { flushPromises, mount } from '@vue/test-utils'
import { readFileSync } from 'node:fs'
import { dirname, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'
import { createPinia } from 'pinia'
import { describe, expect, it, vi } from 'vitest'
import { createMemoryHistory } from 'vue-router'

vi.mock('../../src/services/api', () => ({ fetchVersion: vi.fn() }))

import * as api from '../../src/services/api'
import App from '../../src/App.vue'
import { createAppRouter, routes } from '../../src/router'

const fetchVersion = vi.mocked(api.fetchVersion)

async function mountAt(
  path: string,
  versionResult: () => Promise<{ version: string }> = async () => ({ version: '0.2.1' }),
) {
  fetchVersion.mockReset()
  fetchVersion.mockImplementation(versionResult)
  const router = createAppRouter(createMemoryHistory())
  await router.push(path)
  const wrapper = mount(App, {
    global: { plugins: [createPinia(), router], stubs: { RouterView: true } },
  })
  await router.isReady()
  await flushPromises()
  return wrapper
}

const NAV = ['nav-library', 'nav-ask', 'nav-graph', 'nav-settings'] as const

function expectOnlyCurrent(wrapper: Awaited<ReturnType<typeof mountAt>>, current: string, ariaCurrent = 'true') {
  for (const id of NAV) {
    const link = wrapper.get(`[data-testid="${id}"]`)
    if (id === current) {
      expect(link.classes(), `${id} 應為目前區段`).toContain('is-current')
      expect(link.attributes('aria-current'), `${id} 的 aria-current`).toBe(ariaCurrent)
    } else {
      expect(link.classes(), `${id} 不應為目前區段`).not.toContain('is-current')
      expect(link.attributes('aria-current'), `${id} 不應有 aria-current`).toBeUndefined()
    }
  }
}

describe('區段宣告', () => {
  it('每條路由都宣告了區段,且值合法', () => {
    for (const route of routes) {
      expect(['library', 'ask', 'graph', 'settings'], `路由 ${route.path} 沒有宣告合法的 meta.section`).toContain(
        route.meta?.section,
      )
    }
  })

  it('各路由的區段與字面值表一致,且路由數為 11', () => {
    const expected: Record<string, string> = {
      '/': 'library',
      '/import': 'library',
      '/import/documents': 'library',
      '/items/:id/play': 'library',
      '/items/:id/view': 'library',
      '/import/graph': 'library',
      '/categories/:id/graph': 'graph',
      '/graphs': 'graph',
      '/graphs/:id': 'graph',
      '/ask': 'ask',
      '/settings': 'settings',
    }
    for (const [path, section] of Object.entries(expected)) {
      const route = routes.find((r) => r.path === path)
      expect(route, `找不到路由 ${path}`).toBeDefined()
      expect(route?.meta?.section, `路由 ${path} 的區段`).toBe(section)
    }
    // 新增路由時此條紅,提醒補上面的表
    expect(routes.length).toBe(11)
  })
})

describe('導覽標示目前區段', () => {
  it.each(['/', '/import', '/import/documents', '/items/3/play', '/items/3/view', '/import/graph'])(
    '%s 時只有「資料」是目前區段',
    async (path) => {
      const wrapper = await mountAt(path)
      expectOnlyCurrent(wrapper, 'nav-library')
    },
  )

  it('/ask 時只有「問答」是目前區段,aria-current 是 true 不是 page', async () => {
    const wrapper = await mountAt('/ask')
    expectOnlyCurrent(wrapper, 'nav-ask')
    expect(wrapper.get('[data-testid="nav-ask"]').attributes('aria-current')).not.toBe('page')
  })

  it.each(['/graphs', '/graphs/3'])('%s 時只有「概念圖」是目前區段', async (path) => {
    const wrapper = await mountAt(path)
    expectOnlyCurrent(wrapper, 'nav-graph')
  })

  it('導覽四個連結由左至右為資料、問答、概念圖、設定', async () => {
    const wrapper = await mountAt('/')
    const texts = wrapper.findAll('.app-nav a').map((a) => a.text())
    expect(texts).toEqual(['資料', '問答', '概念圖', '設定'])
  })

  it('/settings 時只有「設定」是目前區段', async () => {
    const wrapper = await mountAt('/settings')
    expectOnlyCurrent(wrapper, 'nav-settings')
  })
})

describe('頂列版號', () => {
  it('回 0.2.1 → 顯示 v0.2.1,且不在連結內', async () => {
    const wrapper = await mountAt('/')
    const el = wrapper.get('[data-testid="app-version"]')
    expect(el.text()).toBe('v0.2.1')
    expect(el.element.closest('a')).toBeNull()
  })

  it('回 0.0.0-dev → 顯示 v0.0.0-dev', async () => {
    const wrapper = await mountAt('/', async () => ({ version: '0.0.0-dev' }))
    expect(wrapper.get('[data-testid="app-version"]').text()).toBe('v0.0.0-dev')
  })

  it('讀取失敗 → 不顯示版號、導覽仍在、沒有錯誤字樣', async () => {
    const wrapper = await mountAt('/', () => Promise.reject(new Error('HTTP 500')))
    expect(wrapper.find('[data-testid="app-version"]').exists()).toBe(false)
    for (const id of NAV) expect(wrapper.find(`[data-testid="${id}"]`).exists()).toBe(true)
    expect(wrapper.text()).not.toContain('HTTP 500')
  })

  it('讀取中(永不回應)→ 不顯示版號、導覽仍在', async () => {
    const wrapper = await mountAt('/', () => new Promise<{ version: string }>(() => {}))
    expect(wrapper.find('[data-testid="app-version"]').exists()).toBe(false)
    for (const id of NAV) expect(wrapper.find(`[data-testid="${id}"]`).exists()).toBe(true)
  })

  it('回空字串 → 不顯示版號', async () => {
    const wrapper = await mountAt('/', async () => ({ version: '' }))
    expect(wrapper.find('[data-testid="app-version"]').exists()).toBe(false)
  })

  it('只讀取一次', async () => {
    await mountAt('/')
    expect(fetchVersion).toHaveBeenCalledTimes(1)
  })
})

describe('版面模式(ask-layout-scroll)', () => {
  it('路由宣告表:只有 /ask 的 meta.layout 為 fill', () => {
    const expected: Record<string, string | undefined> = {
      '/': undefined,
      '/import': undefined,
      '/import/documents': undefined,
      '/items/:id/play': undefined,
      '/items/:id/view': undefined,
      '/categories/:id/graph': undefined,
      '/graphs': undefined,
      '/graphs/:id': undefined,
      '/import/graph': undefined,
      '/ask': 'fill',
      '/settings': undefined,
    }
    for (const [path, layout] of Object.entries(expected)) {
      const route = routes.find((r) => r.path === path)
      expect(route, `找不到路由 ${path}`).toBeDefined()
      expect(route?.meta?.layout, `路由 ${path} 的 layout`).toBe(layout)
    }
  })

  it('/ask 的外殼有 app-shell--fill,其他頁沒有', async () => {
    const ask = await mountAt('/ask')
    expect(ask.get('[data-testid="app-shell"]').classes()).toContain('app-shell--fill')
    for (const path of ['/', '/settings', '/items/3/play']) {
      const w = await mountAt(path)
      expect(w.get('[data-testid="app-shell"]').classes(), path).not.toContain('app-shell--fill')
    }
  })

  it('header 與 main 是 app-shell 的直接子元素,header 在前', async () => {
    const w = await mountAt('/')
    const shell = w.get('[data-testid="app-shell"]').element
    const kids = Array.from(shell.children)
    expect(kids.map((k) => k.tagName)).toEqual(['HEADER', 'MAIN'])
    expect(kids[0].classList.contains('app-header')).toBe(true)
    expect(kids[1].classList.contains('app-main')).toBe(true)
  })
})

// knowledge-graph 4.3:概念圖頁四個新檔的樣式宣告掃描。
// 盲區:只證明原始碼文字不含禁字、有單欄規則,不證明瀏覽器真的這樣排版;
// 它讀原始碼文字、不在 import graph 上,`vitest related` 不會選到它,動到這四個檔就要另外跑它。
describe('概念圖頁樣式宣告(knowledge-graph)', () => {
  const FILES = [
    'components/ConceptIndex.vue',
    'components/ConceptEgoGraph.vue',
    'components/ConceptCard.vue',
    'views/ConceptGraphView.vue',
  ]
  function read(file: string): string {
    return readFileSync(resolve(dirname(fileURLToPath(import.meta.url)), '../../src', file), 'utf8')
  }

  it.each(FILES)('%s 不含強調色、陰影、漸層與 v-html', (file) => {
    const src = read(file).toLowerCase()
    for (const banned of ['--accent', '#2f5d7c', 'box-shadow', 'gradient', 'v-html', 'innerhtml']) {
      expect(src.includes(banned), `${file} 含 ${banned}`).toBe(false)
    }
  })

  it('概念圖頁有三欄 grid 與 ≤ 60rem 的單欄規則', () => {
    const src = read('views/ConceptGraphView.vue')
    expect(src).toContain('grid-template-columns: 14rem minmax(0, 1fr) 22rem')
    expect(src).toContain('@media (max-width: 60rem)')
    expect(src).toContain('min-height: 28rem')
  })

  it('放射狀圖中心:墨色底、白字(盲區:只掃原始碼文字,不證明實際渲染)', () => {
    const src = read('components/ConceptEgoGraph.vue')
    const body = (selector: string): string => {
      const m = new RegExp(`${selector.replace(/[.]/g, '\\.')}\\s*\\{([^}]*)\\}`).exec(src)
      expect(m, `找不到 ${selector}`).not.toBeNull()
      return m?.[1] ?? ''
    }
    expect(body('.center rect')).toMatch(/fill:\s*var\(--ink\)\s*;/)
    expect(body('.center text')).toMatch(/fill:\s*#fff\s*;/)
  })

  it('四個檔都存在(防止掃描對象被改名後測試仍綠)', () => {
    for (const file of FILES) expect(read(file).length).toBeGreaterThan(100)
  })
})

// concept-graph-section 3.4:概念圖首頁的樣式宣告掃描。
// 盲區:只掃原始碼,不證明實際寬度(是否真的沒有橫向捲軸由 5.4 以瀏覽器讀數佐證)。
describe('概念圖首頁樣式宣告(concept-graph-section)', () => {
  function read(file: string): string {
    return readFileSync(resolve(dirname(fileURLToPath(import.meta.url)), '../../src', file), 'utf8')
  }

  it('GraphsView.vue 表格外層宣告 overflow-x: auto(只掃原始碼,不證明實際寬度)', () => {
    const src = read('views/GraphsView.vue')
    expect(src).toMatch(/overflow-x:\s*auto/)
  })

  it('GraphsView.vue 不含強調色與 v-html(只掃原始碼,不證明實際寬度)', () => {
    const src = read('views/GraphsView.vue').toLowerCase()
    for (const banned of ['var(--accent)', '#2f5d7c', 'v-html', 'innerhtml']) {
      expect(src.includes(banned), `GraphsView.vue 含 ${banned}`).toBe(false)
    }
    expect(src.length).toBeGreaterThan(500)
  })

  it('GraphsView.vue 可點列有手指游標(只掃原始碼)', () => {
    expect(read('views/GraphsView.vue')).toMatch(/tr\.clickable\s*\{[^}]*cursor:\s*pointer/)
  })

  it('GraphsView.vue 可點列滑過有底色(只掃原始碼)', () => {
    expect(read('views/GraphsView.vue')).toMatch(/tr\.clickable:hover\s*\{[^}]*background:\s*var\(--bar\)/)
  })
})

// import-source-picker 6.3:停用的一般按鈕要看得出來。盲區:只掃原始碼,不證明實際渲染。
describe('停用按鈕樣式宣告', () => {
  const source = readFileSync(resolve(dirname(fileURLToPath(import.meta.url)), '../../src/App.vue'), 'utf8')

  it('全站 button:disabled 變淡且游標不是手指;primary 的既有規則仍在', () => {
    const body = (selector: RegExp): string => selector.exec(source)?.[1] ?? ''
    for (const rule of [/^button:disabled\s*\{([^}]*)\}/m, /^button\.primary:disabled\s*\{([^}]*)\}/m]) {
      expect(body(rule), String(rule)).toMatch(/opacity:\s*0\.5\s*;/)
      expect(body(rule), String(rule)).toMatch(/cursor:\s*not-allowed\s*;/)
    }
  })
})

import { flushPromises, mount } from '@vue/test-utils'
import { createPinia } from 'pinia'
import { describe, expect, it } from 'vitest'
import { createMemoryHistory } from 'vue-router'
import App from '../../src/App.vue'
import { createAppRouter, routes } from '../../src/router'

async function mountAt(path: string) {
  const router = createAppRouter(createMemoryHistory())
  await router.push(path)
  const wrapper = mount(App, {
    global: { plugins: [createPinia(), router], stubs: { RouterView: true } },
  })
  await router.isReady()
  await flushPromises()
  return wrapper
}

const NAV = ['nav-library', 'nav-ask', 'nav-settings'] as const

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
      expect(['library', 'ask', 'settings'], `路由 ${route.path} 沒有宣告合法的 meta.section`).toContain(
        route.meta?.section,
      )
    }
  })

  it('各路由的區段與字面值表一致,且路由數為 7', () => {
    const expected: Record<string, string> = {
      '/': 'library',
      '/import': 'library',
      '/import/documents': 'library',
      '/items/:id/play': 'library',
      '/items/:id/view': 'library',
      '/ask': 'ask',
      '/settings': 'settings',
    }
    for (const [path, section] of Object.entries(expected)) {
      const route = routes.find((r) => r.path === path)
      expect(route, `找不到路由 ${path}`).toBeDefined()
      expect(route?.meta?.section, `路由 ${path} 的區段`).toBe(section)
    }
    // 新增路由時此條紅,提醒補上面的表
    expect(routes.length).toBe(7)
  })
})

describe('導覽標示目前區段', () => {
  it.each(['/', '/import', '/import/documents', '/items/3/play', '/items/3/view'])(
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

  it('/settings 時只有「設定」是目前區段', async () => {
    const wrapper = await mountAt('/settings')
    expectOnlyCurrent(wrapper, 'nav-settings')
  })
})

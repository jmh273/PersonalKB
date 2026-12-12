import { flushPromises, mount } from '@vue/test-utils'
import { describe, expect, it, vi } from 'vitest'
import { createMemoryHistory } from 'vue-router'

// App 掛載時會讀版號;避免打真的 fetch(其餘匯出維持原樣,頁面元件 import 它們)
vi.mock('../../src/services/api', async (importOriginal) => ({
  ...(await importOriginal<typeof import('../../src/services/api')>()),
  fetchVersion: vi.fn().mockResolvedValue({ version: '0.2.1' }),
}))

import App from '../../src/App.vue'
import { createAppRouter } from '../../src/router'
import DocumentImportView from '../../src/views/DocumentImportView.vue'
import DocumentView from '../../src/views/DocumentView.vue'
import AskView from '../../src/views/AskView.vue'
import SettingsView from '../../src/views/SettingsView.vue'

describe('路由與導覽', () => {
  it('三條導覽連到 /、/ask、/settings', async () => {
    const router = createAppRouter(createMemoryHistory())
    // 以 stub 取代各頁,只驗導覽
    const wrapper = mount(App, {
      global: { plugins: [router], stubs: { RouterView: true } },
    })
    await router.isReady()
    await flushPromises()
    expect(wrapper.get('[data-testid="nav-library"]').attributes('href')).toBe('/')
    expect(wrapper.get('[data-testid="nav-ask"]').attributes('href')).toBe('/ask')
    expect(wrapper.get('[data-testid="nav-settings"]').attributes('href')).toBe('/settings')
    expect(wrapper.get('[data-testid="nav-library"]').text()).toBe('資料')
    expect(wrapper.get('[data-testid="nav-ask"]').text()).toBe('問答')
    expect(wrapper.get('[data-testid="nav-settings"]').text()).toBe('設定')
  })

  it('/ask、/settings 解析到對應元件', () => {
    const router = createAppRouter(createMemoryHistory())
    expect(router.resolve('/ask').matched[0]?.components?.default).toBe(AskView)
    expect(router.resolve('/settings').matched[0]?.components?.default).toBe(SettingsView)
  })

  it('/import/documents、/items/3/view 解析到對應元件', () => {
    const router = createAppRouter(createMemoryHistory())
    expect(router.resolve('/import/documents').matched[0]?.components?.default).toBe(DocumentImportView)
    expect(router.resolve('/items/3/view').matched[0]?.components?.default).toBe(DocumentView)
  })
})

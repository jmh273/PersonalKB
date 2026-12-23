import { flushPromises, mount } from '@vue/test-utils'
import { createPinia } from 'pinia'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { createMemoryHistory } from 'vue-router'

vi.mock('../../src/services/settings', () => ({ getSettings: vi.fn() }))
vi.mock('../../src/services/api', () => ({ listCategories: vi.fn(), listItems: vi.fn() }))
vi.mock('../../src/services/usage', () => ({ getUsage: vi.fn() }))
vi.mock('../../src/services/indexing', () => ({ getIndexStatus: vi.fn() }))
vi.mock('../../src/services/components', () => ({
  listComponents: vi.fn(),
  installComponent: vi.fn(),
  cancelComponentJob: vi.fn(),
  removeComponent: vi.fn(),
}))

import * as api from '../../src/services/api'
import { createAppRouter } from '../../src/router'
import * as cp from '../../src/services/components'
import * as ix from '../../src/services/indexing'
import * as st from '../../src/services/settings'
import * as us from '../../src/services/usage'
import SettingsView from '../../src/views/SettingsView.vue'

const sel = (id: string) => `[data-testid="${id}"]`

async function mountView(url: string) {
  const router = createAppRouter(createMemoryHistory())
  await router.push(url)
  await router.isReady()
  const wrapper = mount(SettingsView, { global: { plugins: [createPinia(), router] } })
  await flushPromises()
  return wrapper
}

beforeEach(() => {
  vi.resetAllMocks()
  vi.mocked(api.listCategories).mockResolvedValue([])
  vi.mocked(api.listItems).mockResolvedValue([])
  vi.mocked(st.getSettings).mockReturnValue(new Promise(() => {}))
  vi.mocked(us.getUsage).mockReturnValue(new Promise(() => {}))
  vi.mocked(ix.getIndexStatus).mockReturnValue(new Promise(() => {}))
  vi.mocked(cp.listComponents).mockResolvedValue([
    {
      id: 'ocr',
      name: 'PDF 文字辨識',
      state: 'not_installed',
      installed_version: null,
      action: 'install',
      available: true,
      download_bytes: 110519214,
      reason: null,
      error: '下載停住太久,請再試一次',
      job: null,
    },
  ])
})

describe('SettingsView 元件頁籤', () => {
  it('?tab=components → 選取「元件」,面板內有 PDF 文字辨識', async () => {
    const w = await mountView('/settings?tab=components')
    expect(w.get(sel('tab-components')).attributes('aria-selected')).toBe('true')
    const panel = w.get(sel('panel-components'))
    expect(panel.isVisible()).toBe(true)
    expect(panel.get(sel('component-ocr')).text()).toContain('PDF 文字辨識')
    for (const id of ['key-input', 'rebuild', 'new-category']) {
      const el = w.find(sel(id))
      expect(el.exists() && el.isVisible(), id).toBe(false)
    }
  })

  it('元件失敗只在元件面板內,頁籤列之上沒有錯誤', async () => {
    const w = await mountView('/settings?tab=usage')
    expect(w.element.querySelector(':scope > [data-testid="error"]')).toBeNull()
    expect(w.get(sel('panel-components')).isVisible()).toBe(false)
    expect(w.get(`${sel('panel-components')} ${sel('component-error')}`).text()).toBe(
      '下載停住太久,請再試一次',
    )
    expect(vi.mocked(cp.installComponent)).not.toHaveBeenCalled()
  })
})

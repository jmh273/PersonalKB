import { mount } from '@vue/test-utils'
import { createPinia } from 'pinia'
import { describe, expect, it } from 'vitest'
import { createMemoryHistory } from 'vue-router'
import Breadcrumb from '../../src/components/Breadcrumb.vue'
import { createAppRouter } from '../../src/router'

function mountCrumb(props: Record<string, unknown>) {
  return mount(Breadcrumb, {
    props: props as never,
    global: { plugins: [createPinia(), createAppRouter(createMemoryHistory())] },
  })
}

describe('Breadcrumb 根(concept-graph-section)', () => {
  it('預設根為「資料」(breadcrumb-library),沒有 breadcrumb-graphs', () => {
    const w = mountCrumb({ current: '匯入文件' })
    const root = w.get('[data-testid="breadcrumb-library"]')
    expect(root.text()).toBe('資料')
    expect(root.attributes('href')).toBe('/')
    expect(w.find('[data-testid="breadcrumb-graphs"]').exists()).toBe(false)
    expect(w.get('[data-testid="breadcrumb-current"]').text()).toBe('匯入文件')
  })

  it('預設根且給 categoryId → 連到該分類清單', () => {
    const w = mountCrumb({ current: 'x', categoryId: 4 })
    expect(w.get('[data-testid="breadcrumb-library"]').attributes('href')).toBe('/?category=4')
  })

  it('root="graphs":根為「概念圖」連 /graphs(breadcrumb-graphs),沒有 breadcrumb-library', () => {
    const w = mountCrumb({ current: '中醫', root: 'graphs' })
    const root = w.get('[data-testid="breadcrumb-graphs"]')
    expect(root.text()).toBe('概念圖')
    expect(root.attributes('href')).toBe('/graphs')
    expect(w.find('[data-testid="breadcrumb-library"]').exists()).toBe(false)
    expect(w.get('[data-testid="breadcrumb-current"]').text()).toBe('中醫')
  })

  it('root="graphs" 不受 categoryId 影響', () => {
    const w = mountCrumb({ current: '中醫', root: 'graphs', categoryId: 7 })
    expect(w.get('[data-testid="breadcrumb-graphs"]').attributes('href')).toBe('/graphs')
  })
})

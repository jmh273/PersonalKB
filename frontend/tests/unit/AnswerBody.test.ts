import { mount } from '@vue/test-utils'
import { describe, expect, it } from 'vitest'

import AnswerBody from '../../src/components/AnswerBody.vue'
import type { Source } from '../../src/services/ask'

const RouterLinkStub = {
  props: ['to'],
  template: '<a class="rl" :data-to="JSON.stringify(to)"><slot /></a>',
}

const source: Source = {
  code: 1,
  item_id: 10,
  title: '週會',
  category_name: '會議',
  timed: true,
  start_ms: 75500,
  end_ms: 80000,
  excerpt: '預算',
  kind: 'recording',
  doc_type: null,
  page: null,
  heading_path: null,
  line_from: null,
  line_to: null,
}

function render(answer: string, sources: Source[]) {
  return mount(AnswerBody, {
    props: { answer, sources },
    global: { stubs: { RouterLink: RouterLinkStub } },
  })
}

describe('AnswerBody', () => {
  it('renders a code that is in sources as a link', () => {
    const wrapper = render('預算[S1]。', [source])
    expect(wrapper.find('[data-testid="code-S1"]').exists()).toBe(true)
    expect(wrapper.findAll('a.rl')).toHaveLength(1)
  })

  it('renders a code that is not in sources as plain text, not a link', () => {
    const wrapper = render('預算[S1]與帳外[S9]。', [source])
    expect(wrapper.find('[data-testid="code-S9"]').exists()).toBe(false)
    expect(wrapper.findAll('a.rl')).toHaveLength(1) // 只有 S1
    expect(wrapper.text()).toContain('S9') // 仍顯示代號,只是不可點
  })
})

import { mount } from '@vue/test-utils'
import { describe, expect, it } from 'vitest'
import ConfirmDialog from '../../src/components/ConfirmDialog.vue'

describe('ConfirmDialog', () => {
  it('按確認 emit confirm,不 emit cancel', async () => {
    const w = mount(ConfirmDialog, { props: { target: '週會' } })
    await w.get('[data-testid="confirm-ok"]').trigger('click')
    expect(w.emitted('confirm')).toHaveLength(1)
    expect(w.emitted('cancel')).toBeUndefined()
  })

  it('按取消 emit cancel,不 emit confirm', async () => {
    const w = mount(ConfirmDialog, { props: { target: '週會' } })
    await w.get('[data-testid="confirm-cancel"]').trigger('click')
    expect(w.emitted('cancel')).toHaveLength(1)
    expect(w.emitted('confirm')).toBeUndefined()
  })

  it('Esc 視為取消', () => {
    const w = mount(ConfirmDialog)
    window.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape' }))
    expect(w.emitted('cancel')).toHaveLength(1)
    expect(w.emitted('confirm')).toBeUndefined()
    w.unmount()
  })

  it('帶對象名稱時顯示它;沒帶就沒有該元素', () => {
    expect(mount(ConfirmDialog, { props: { target: '週會' } }).get('[data-testid="confirm-target"]').text()).toBe('週會')
    expect(mount(ConfirmDialog).find('[data-testid="confirm-target"]').exists()).toBe(false)
  })
})

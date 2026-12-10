import { beforeEach, describe, expect, it } from 'vitest'
import { getLastSourcePath, setLastSourcePath } from '../../src/services/prefs'

describe('services/prefs', () => {
  beforeEach(() => localStorage.clear())

  it('沒存過 → 空字串', () => {
    expect(getLastSourcePath()).toBe('')
  })

  it('寫入後讀回同一個路徑', () => {
    setLastSourcePath('D:\\錄音\\會議')
    expect(getLastSourcePath()).toBe('D:\\錄音\\會議')
  })
})

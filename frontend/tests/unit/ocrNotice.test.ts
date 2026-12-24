// 辨識元件說明的句子(import-source-picker design D7)。預期值寫字面值。
import { describe, expect, it } from 'vitest'
import { beforeImportNotice, resultNotice } from '../../src/utils/ocrNotice'
import type { OcrComponent, RecognitionNeed } from '../../src/utils/ocrNotice'

function component(over: Partial<OcrComponent>): OcrComponent {
  return {
    name: 'PDF 文字辨識',
    state: 'not_installed',
    action: 'install',
    download_bytes: 93_323_264, // 89 MB
    job: null,
    ...over,
  }
}

function need(over: Partial<RecognitionNeed>): RecognitionNeed {
  return { pages: [3, 5], whole: false, component: 'not_installed', action: 'install', ...over }
}

describe('beforeImportNotice', () => {
  it.each<[string, Partial<OcrComponent>, string, string | null]>([
    [
      '未安裝',
      {},
      '掃描的 PDF 要安裝「PDF 文字辨識」元件(約 89 MB)才能搜尋與問答;可以先匯入,裝好後自動辨識。',
      '前往安裝',
    ],
    [
      '太舊',
      { state: 'incompatible', action: 'update' },
      '掃描的 PDF 要更新「PDF 文字辨識」元件(約 89 MB)才能搜尋與問答;可以先匯入,更新後自動辨識。',
      '前往更新',
    ],
    [
      '比程式新',
      { state: 'incompatible', action: null },
      '「PDF 文字辨識」元件比程式新,要先更新程式,掃描的 PDF 才能搜尋與問答;可以先匯入,更新程式後自動辨識。',
      null,
    ],
    [
      '損壞',
      { state: 'broken' },
      '「PDF 文字辨識」元件檔案不完整,重新下載(約 89 MB)後,掃描的 PDF 才能搜尋與問答;可以先匯入,重新下載後自動辨識。',
      '前往重新下載',
    ],
    [
      '不支援',
      { state: 'unsupported' },
      '這個環境不能辨識掃描的 PDF:可以匯入,但掃描的頁不能搜尋與問答。',
      null,
    ],
  ])('%s', (_name, over, text, link) => {
    expect(beforeImportNotice(component(over))).toEqual({ text, link })
  })

  it('不支援的環境不叫人安裝;對照:未安裝會', () => {
    const unsupported = beforeImportNotice(component({ state: 'unsupported' }))
    expect(unsupported?.text).not.toContain('安裝')
    expect(unsupported?.link).toBeNull()
    expect(beforeImportNotice(component({}))?.text).toContain('安裝')
  })

  it('大小取自元件資訊;沒有時整個括號不寫', () => {
    expect(beforeImportNotice(component({ download_bytes: 12_582_912 }))?.text).toContain('元件(約 12 MB)才能')
    for (const state of ['not_installed', 'broken'] as const) {
      const text = beforeImportNotice(component({ state, download_bytes: null }))?.text ?? ''
      expect(text).not.toBe('')
      expect(text).not.toContain('(')
      expect(text).not.toContain('MB')
    }
  })

  it('元件可用、正在下載或安裝 → 不說話', () => {
    expect(beforeImportNotice(component({ state: 'installed', action: null }))).toBeNull()
    expect(beforeImportNotice(component({ job: { phase: 'downloading' } }))).toBeNull()
  })
})

describe('resultNotice', () => {
  it.each<[string, Partial<RecognitionNeed>, string, string | null]>([
    ['未安裝', {}, '安裝元件後會自動辨識', '前往安裝'],
    ['太舊', { component: 'incompatible', action: 'update' }, '更新元件後會自動辨識', '前往更新'],
    ['比程式新', { component: 'incompatible', action: null }, '更新程式後會自動辨識', null],
    ['損壞', { component: 'broken' }, '重新下載元件後會自動辨識', '前往重新下載'],
    ['不支援', { component: 'unsupported' }, '這個環境不能辨識,這些內容搜尋不到', null],
  ])('%s', (_name, over, tail, link) => {
    expect(resultNotice(need(over))).toEqual({
      text: `已匯入。第 3、5 頁是掃描圖片或文字無法讀取,${tail}`,
      link,
    })
  })

  it('整份都待辨識 → 不列頁碼', () => {
    expect(resultNotice(need({ pages: [1, 2], whole: true })).text).toBe(
      '已匯入。整份都是掃描圖片或文字無法讀取,安裝元件後會自動辨識',
    )
  })

  it('超過 10 頁只列前 10 頁與總頁數', () => {
    const pages = [1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12]
    expect(resultNotice(need({ pages })).text).toBe(
      '已匯入。第 1、2、3、4、5、6、7、8、9、10 等共 12 頁是掃描圖片或文字無法讀取,安裝元件後會自動辨識',
    )
  })
})

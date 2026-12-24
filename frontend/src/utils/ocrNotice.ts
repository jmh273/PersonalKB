// 辨識元件不能用時,匯入頁要說的話(import-source-picker design D7):後端給事實,這裡組句子。
import { formatMegabytes, formatPageList } from './format'

export type OcrComponentState = 'unsupported' | 'not_installed' | 'installed' | 'incompatible' | 'broken'

export interface OcrComponent {
  name: string
  state: OcrComponentState
  action: 'install' | 'update' | null
  download_bytes: number | null
  // 正在下載或安裝時不為 null
  job: object | null
}

export interface RecognitionNeed {
  pages: number[]
  whole: boolean
  component: Exclude<OcrComponentState, 'installed'>
  action: 'install' | 'update' | null
}

export interface OcrNotice {
  text: string
  // 前往「元件」頁籤的連結文字;使用者在那裡無事可做時為 null
  link: string | null
}

// 匯入前:元件可用或正在下載、安裝時不說話
export function beforeImportNotice(component: OcrComponent): OcrNotice | null {
  const { state, action, job } = component
  if (state === 'installed' || job !== null) return null
  const name = `「${component.name}」元件`
  const size =
    component.download_bytes === null ? '' : `(約 ${formatMegabytes(component.download_bytes)})`
  if (state === 'not_installed') {
    return {
      text: `掃描的 PDF 要安裝${name}${size}才能搜尋與問答;可以先匯入,裝好後自動辨識。`,
      link: '前往安裝',
    }
  }
  if (state === 'incompatible' && action === 'update') {
    return {
      text: `掃描的 PDF 要更新${name}${size}才能搜尋與問答;可以先匯入,更新後自動辨識。`,
      link: '前往更新',
    }
  }
  if (state === 'incompatible') {
    return {
      text: `${name}比程式新,要先更新程式,掃描的 PDF 才能搜尋與問答;可以先匯入,更新程式後自動辨識。`,
      link: null,
    }
  }
  if (state === 'broken') {
    return {
      text: `${name}檔案不完整,重新下載${size}後,掃描的 PDF 才能搜尋與問答;可以先匯入,重新下載後自動辨識。`,
      link: '前往重新下載',
    }
  }
  return {
    text: '這個環境不能辨識掃描的 PDF:可以匯入,但掃描的頁不能搜尋與問答。',
    link: null,
  }
}

function afterImport(need: RecognitionNeed): { next: string; link: string | null } {
  if (need.component === 'not_installed') {
    return { next: '安裝元件後會自動辨識', link: '前往安裝' }
  }
  if (need.component === 'incompatible') {
    return need.action === 'update'
      ? { next: '更新元件後會自動辨識', link: '前往更新' }
      : { next: '更新程式後會自動辨識', link: null }
  }
  if (need.component === 'broken') {
    return { next: '重新下載元件後會自動辨識', link: '前往重新下載' }
  }
  return { next: '這個環境不能辨識,這些內容搜尋不到', link: null }
}

// 匯入結果:哪幾頁讀不到文字、接下來怎麼做
export function resultNotice(need: RecognitionNeed): OcrNotice {
  const pages = need.whole ? '整份都' : formatPageList(need.pages)
  const { next, link } = afterImport(need)
  return { text: `已匯入。${pages}是掃描圖片或文字無法讀取,${next}`, link }
}

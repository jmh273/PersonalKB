// 最近一次讀取成功的來源路徑(design D10):經 services/ 存取 localStorage。
const KEY = 'pkb.lastSourcePath'

export function getLastSourcePath(): string {
  try {
    return localStorage.getItem(KEY) ?? ''
  } catch {
    return ''
  }
}

export function setLastSourcePath(path: string): void {
  try {
    localStorage.setItem(KEY, path)
  } catch {
    // 儲存不可用時略過:只是少了預填
  }
}

// 文件來源路徑與錄音的分開存:兩者常在不同資料夾。
const DOC_KEY = 'pkb.lastDocumentPath'

export function getLastDocumentPath(): string {
  try {
    return localStorage.getItem(DOC_KEY) ?? ''
  } catch {
    return ''
  }
}

export function setLastDocumentPath(path: string): void {
  try {
    localStorage.setItem(DOC_KEY, path)
  } catch {
    // 儲存不可用時略過:只是少了預填
  }
}

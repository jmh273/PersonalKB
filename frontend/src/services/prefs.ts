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

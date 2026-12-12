// 守門:ask-layout-scroll 的版面宣告(頂列固定、問答頁兩欄各自捲動、費用靠右、圖示按鈕不用強調色)。
// 盲區:只證明宣告寫在原始碼文字裡,不證明瀏覽器真的這樣排版、不證明沒被其他規則覆寫;
// 它讀原始碼文字、不在 import graph 上,`vitest related` 不會選到它,
// 動到 App.vue、AskView.vue、ConversationList.vue、ConversationTurn.vue 就要另外跑它。
import { readFileSync } from 'node:fs'
import { dirname, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'
import { describe, expect, it } from 'vitest'

// 以字串形式的 import.meta.url 換算路徑(jsdom 環境下 new URL 會是 jsdom 的實作,換算出錯路徑)
function read(file: string): string {
  return readFileSync(resolve(dirname(fileURLToPath(import.meta.url)), '../../src', file), 'utf8')
}

function escapeRe(s: string): string {
  return s.replace(/[.*+?^${}()|[\]\\>]/g, '\\$&')
}

// 回傳所有「行首(可縮排)為該選擇器、後接 ` {`」的規則區塊內文(含 @media 內的同名規則)
function blocks(source: string, selector: string): string[] {
  const re = new RegExp(`^[ \\t]*${escapeRe(selector)} \\{([^}]*)\\}`, 'gm')
  return [...source.matchAll(re)].map((m) => m[1])
}

function someBlockHas(source: string, selector: string, decls: string[]): boolean {
  return blocks(source, selector).some((b) => decls.every((d) => b.includes(d)))
}

const app = read('App.vue')
const ask = read('views/AskView.vue')
const list = read('components/ConversationList.vue')
const turn = read('components/ConversationTurn.vue')

describe('blocks helper 自測', () => {
  it('同名規則(含 @media 內)回傳兩個區塊,不存在的選擇器回傳空陣列', () => {
    const css = `.a {\n  color: red;\n}\n@media (max-width: 640px) {\n  .a {\n    color: blue;\n  }\n}\n.b {\n  x: y;\n}\n`
    expect(blocks(css, '.a')).toHaveLength(2)
    expect(blocks(css, '.b')).toHaveLength(1)
    expect(blocks(css, '.c')).toHaveLength(0)
  })
})

describe('App.vue', () => {
  it('.app-header 固定在頂端', () => {
    expect(someBlockHas(app, '.app-header', ['position: sticky', 'top: 0', 'z-index: 20'])).toBe(true)
  })
  it('html 有 scroll-padding-top: 4rem', () => {
    expect(someBlockHas(app, 'html', ['scroll-padding-top: 4rem'])).toBe(true)
  })
  it('.app-shell--fill 佔滿視窗高度且有矮視窗下限', () => {
    expect(someBlockHas(app, '.app-shell--fill', ['height: 100dvh', 'min-height: 30rem'])).toBe(true)
  })
  it('.app-shell--fill > .app-main 可縮', () => {
    expect(someBlockHas(app, '.app-shell--fill > .app-main', ['min-height: 0'])).toBe(true)
  })
})

describe('views/AskView.vue', () => {
  it('.turns 獨立捲動', () => {
    expect(someBlockHas(ask, '.turns', ['overflow-y: auto'])).toBe(true)
  })
  it('.composer 不再 sticky、不再負 margin', () => {
    const all = blocks(ask, '.composer')
    expect(all.length).toBeGreaterThan(0)
    for (const b of all) {
      expect(b).not.toContain('sticky')
      expect(b).not.toContain('margin-bottom: -2rem')
    }
  })
  it('.columns 有固定單列高度', () => {
    expect(someBlockHas(ask, '.columns', ['grid-template-rows: minmax(0, 1fr)'])).toBe(true)
  })
})

describe('components/ConversationList.vue', () => {
  it('.conv-items 獨立捲動', () => {
    expect(someBlockHas(list, '.conv-items', ['overflow-y: auto'])).toBe(true)
  })
  for (const bad of ['100vh', '--accent', '#2f5d7c', 'outline: none', '<img', '@import', 'url(']) {
    it(`整檔不含 ${bad}`, () => {
      expect(list.toLowerCase()).not.toContain(bad.toLowerCase())
    })
  }
})

describe('components/ConversationTurn.vue', () => {
  it('.cost 靠右', () => {
    expect(someBlockHas(turn, '.cost', ['justify-content: flex-end'])).toBe(true)
  })
})

describe('四個檔都沒有陰影與漸層', () => {
  const files: Record<string, string> = { 'App.vue': app, 'AskView.vue': ask, 'ConversationList.vue': list, 'ConversationTurn.vue': turn }
  for (const [name, src] of Object.entries(files)) {
    for (const bad of ['box-shadow', 'gradient']) {
      it(`${name} 不含 ${bad}`, () => {
        expect(src).not.toContain(bad)
      })
    }
  }
})

// ---- 窄螢幕重設(design D3 修正):需要分辨規則在不在 @media 內、選擇器清單 ----
// 以括號計數取出所有「@media <query> {」的內文
function mediaBodies(source: string, query: string): string[] {
  const out: string[] = []
  const head = `@media ${query} {`
  let from = 0
  for (;;) {
    const start = source.indexOf(head, from)
    if (start === -1) return out
    let depth = 1
    let i = start + head.length
    while (i < source.length && depth > 0) {
      if (source[i] === '{') depth++
      else if (source[i] === '}') depth--
      i++
    }
    out.push(source.slice(start + head.length, i - 1))
    from = i
  }
}

// 移除所有 @media 區塊後的原始碼
function outsideMedia(source: string): string {
  let result = ''
  let i = 0
  for (;;) {
    const start = source.indexOf('@media', i)
    if (start === -1) return result + source.slice(i)
    result += source.slice(i, start)
    const open = source.indexOf('{', start)
    let depth = 1
    let j = open + 1
    while (j < source.length && depth > 0) {
      if (source[j] === '{') depth++
      else if (source[j] === '}') depth--
      j++
    }
    i = j
  }
}

// 把(不含巢狀 @media 的)CSS 拆成規則;選擇器清單以逗號分隔、可跨行
function rules(css: string): { selectors: string[]; body: string }[] {
  return [...css.matchAll(/([^{}]+)\{([^{}]*)\}/g)].map((m) => ({
    selectors: m[1].split(',').map((x) => x.trim()).filter(Boolean),
    body: m[2],
  }))
}

describe('窄螢幕重設 helper 自測', () => {
  it('mediaBodies / rules / outsideMedia 對內嵌字串給出各自不同的答案', () => {
    const css = `.x {\n  display: flex;\n}\n@media (max-width: 640px) {\n  .a,\n  .b {\n    display: block;\n  }\n}\n`
    const bodies = mediaBodies(css, '(max-width: 640px)')
    expect(bodies).toHaveLength(1)
    expect(rules(bodies[0]).map((r) => r.selectors)).toEqual([['.a', '.b']])
    expect(outsideMedia(css)).not.toContain('display: block')
    expect(outsideMedia(css)).toContain('display: flex')
    expect(mediaBodies(css, '(max-width: 100px)')).toHaveLength(0)
  })
})

describe('窄螢幕(640px 以下)重設', () => {
  const NARROW = '(max-width: 640px)'
  it('AskView:640px 內 .ask、.left、.right 各自在某條規則中且 display: block', () => {
    const rs = mediaBodies(ask, NARROW).flatMap(rules)
    for (const sel of ['.ask', '.left', '.right']) {
      expect(
        rs.some((r) => r.selectors.includes(sel) && r.body.includes('display: block')),
        `${sel} 在 640px 內沒有 display: block`,
      ).toBe(true)
    }
  })
  it('AskView:媒體查詢外沒有 .ask、.left、.right 的 display: block', () => {
    const bad = rules(outsideMedia(ask)).filter(
      (r) => r.selectors.some((x) => ['.ask', '.left', '.right'].includes(x)) && r.body.includes('display: block'),
    )
    expect(bad).toEqual([])
  })
  it('ConversationList:640px 內 .conv-items 有 flex: none 與 max-height: 40vh', () => {
    const rs = mediaBodies(list, NARROW).flatMap(rules)
    expect(
      rs.some((r) => r.selectors.includes('.conv-items') && r.body.includes('flex: none') && r.body.includes('max-height: 40vh')),
    ).toBe(true)
  })
})

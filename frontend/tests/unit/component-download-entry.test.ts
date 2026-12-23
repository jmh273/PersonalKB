// @vitest-environment node
// 守門:元件只從元件頁籤下載(component-manager「只從元件頁籤下載」)。
// 掃 src 全部原始碼(去掉註解):installComponent 只能出現在服務本身與 ComponentsPanel.vue;
// 服務模組也不得被整包匯入、轉出或動態匯入(那樣可以不寫出名字就呼叫)。
// 射程:看不到字串拼接的呼叫,也看不到繞過服務層自己 fetch 端點的寫法。
import { readFileSync, readdirSync } from 'node:fs'
import { dirname, relative, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'
import { describe, expect, it } from 'vitest'

const SRC = resolve(dirname(fileURLToPath(import.meta.url)), '../../src')
const SERVICE = 'services/components.ts'

const files = (readdirSync(SRC, { recursive: true, encoding: 'utf8' }) as string[])
  .map((f) => f.replace(/\\/g, '/'))
  .filter((f) => /\.(ts|vue)$/.test(f))

function code(file: string): string {
  return readFileSync(resolve(SRC, file), 'utf8')
    .replace(/<!--[\s\S]*?-->/g, '')
    .replace(/\/\*[\s\S]*?\*\//g, '')
    .replace(/(^|[^:'"`\\])\/\/.*$/gm, '$1')
}

function isService(from: string, specifier: string): boolean {
  if (!specifier.startsWith('.')) return false
  const target = relative(SRC, resolve(SRC, dirname(from), specifier)).replace(/\\/g, '/')
  return `${target.replace(/\.ts$/, '')}.ts` === SERVICE
}

describe('元件下載的入口', () => {
  it('掃描看得到服務的定義與面板的呼叫(錨點)', () => {
    expect(files).toContain(SERVICE)
    expect(code(SERVICE)).toContain('export function installComponent')
    const panel = code('components/ComponentsPanel.vue')
    expect(panel).toMatch(/\binstallComponent\b/)
    const specifiers = [...panel.matchAll(/from\s+'([^']+)'/g)].map((m) => m[1]!)
    expect(specifiers.some((s) => isService('components/ComponentsPanel.vue', s))).toBe(true)
  })

  it('installComponent 只有 ComponentsPanel.vue 使用', () => {
    const users = files.filter((f) => f !== SERVICE && /\binstallComponent\b/.test(code(f)))
    expect(users).toEqual(['components/ComponentsPanel.vue'])
  })

  it('服務模組沒有被整包匯入、轉出或動態匯入', () => {
    const wholesale = /(?:import\s*\*\s*as\s+\w+\s+from|export\s*\*(?:\s*as\s+\w+)?\s+from|import\s*\()\s*['"]([^'"]+)['"]/g
    const offenders = files.filter((f) => [...code(f).matchAll(wholesale)].some((m) => isService(f, m[1]!)))
    expect(offenders).toEqual([])
  })
})

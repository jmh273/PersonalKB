<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import CategoryManager from '../components/CategoryManager.vue'
import ComponentsPanel from '../components/ComponentsPanel.vue'
import ConfirmDialog from '../components/ConfirmDialog.vue'
import {
  estimateIndex,
  getIndexStatus,
  rebuildIndex,
  type IndexEstimate,
  type IndexStatus,
} from '../services/indexing'
import {
  deleteKey,
  getSettings,
  patchSettings,
  putKbDir,
  putKey,
  type Settings,
} from '../services/settings'
import { getUsage, type Usage, type UsageGroup } from '../services/usage'
import { formatUsd } from '../utils/money'

interface PriceDraft {
  model: string
  input: string
  output: string
  checked_on: string
  stale: boolean
}

const TABS = [
  { id: 'categories', label: '分類' },
  { id: 'ai', label: 'AI 服務' },
  { id: 'usage', label: '用量' },
  { id: 'kb', label: '知識庫' },
  { id: 'components', label: '元件' },
] as const

const route = useRoute()
const router = useRouter()
const tabRefs = ref<HTMLButtonElement[]>([])

// 目前頁籤由網址 ?tab= 推導;缺少或無效時顯示「分類」(不改寫網址)
const active = computed<(typeof TABS)[number]['id']>(() => {
  const raw = route.query.tab
  const v = Array.isArray(raw) ? raw[0] : raw
  return TABS.find((t) => t.id === v)?.id ?? 'categories'
})

function select(id: (typeof TABS)[number]['id']): void {
  if (id === active.value) return
  void router.push({ path: '/settings', query: { tab: id } })
}

async function onTabKeydown(e: KeyboardEvent, i: number): Promise<void> {
  const last = TABS.length - 1
  let n: number
  if (e.key === 'ArrowRight') n = (i + 1) % TABS.length
  else if (e.key === 'ArrowLeft') n = (i + last) % TABS.length
  else if (e.key === 'Home') n = 0
  else if (e.key === 'End') n = last
  else return
  e.preventDefault()
  select(TABS[n].id)
  await nextTick()
  tabRefs.value[n]?.focus()
}

const POLL_MS = 2000
const PURPOSE_LABEL: Record<string, string> = {
  answer: '問答回答',
  query_embedding: '問題向量',
  index_embedding: '建索引',
  query_rewrite: '問題改寫',
  transcription: '語音轉寫',
}
const SOURCE_LABEL: Record<string, string> = { default: '預設', env: '環境設定', ui: '設定頁' }
const GLOBAL_LABEL: Record<string, string> = {
  missing: '尚未建立索引',
  stale: '索引已過期',
  model_changed: '嵌入模型已更換,需重算',
}

const settings = ref<Settings | null>(null)
const usage = ref<Usage | null>(null)
const indexStatus = ref<IndexStatus | null>(null)
const error = ref('')

const keyInput = ref('')
const textModel = ref('')
const embeddingModel = ref('')
const prices = ref<PriceDraft[]>([])
const kbDirInput = ref('')

const confirmClearKey = ref(false)
const estimate = ref<IndexEstimate | null>(null)
const confirmKbDir = ref(false)

let timer: ReturnType<typeof setTimeout> | null = null

function fail(e: unknown): void {
  error.value = e instanceof Error ? e.message : String(e)
}

function applySettings(value: Settings): void {
  settings.value = value
  textModel.value = value.text_model
  embeddingModel.value = value.embedding_model
  prices.value = value.prices.map((p) => ({
    model: p.model,
    input: p.input === null ? '' : String(p.input),
    output: p.output === null ? '' : String(p.output),
    checked_on: p.checked_on,
    stale: p.stale,
  }))
}

async function run(action: () => Promise<void>): Promise<void> {
  error.value = ''
  try {
    await action()
  } catch (e) {
    fail(e)
  }
}

function schedulePoll(): void {
  if (timer !== null) clearTimeout(timer)
  timer = null
  if (!indexStatus.value?.job.running) return
  timer = setTimeout(async () => {
    try {
      indexStatus.value = await getIndexStatus()
    } catch (e) {
      fail(e)
      return
    }
    schedulePoll()
  }, POLL_MS)
}

onMounted(() => {
  void run(async () => applySettings(await getSettings()))
  void run(async () => {
    usage.value = await getUsage()
  })
  void run(async () => {
    indexStatus.value = await getIndexStatus()
    schedulePoll()
  })
})
onBeforeUnmount(() => {
  if (timer !== null) clearTimeout(timer)
})

function saveKey(): Promise<void> {
  return run(async () => {
    const key = keyInput.value.trim()
    if (!key) return
    applySettings(await putKey(key))
    keyInput.value = ''
  })
}

function clearKey(): Promise<void> {
  confirmClearKey.value = false
  return run(async () => applySettings(await deleteKey()))
}

function saveModels(): Promise<void> {
  return run(async () =>
    applySettings(
      await patchSettings({ text_model: textModel.value, embedding_model: embeddingModel.value }),
    ),
  )
}

function parsePrice(text: string, row: number, column: string): number | null {
  const trimmed = text.trim()
  if (trimmed === '') return null
  const value = Number(trimmed)
  if (!Number.isFinite(value)) throw new Error(`第 ${row} 列的${column}不是數字`)
  return value
}

function savePrices(): Promise<void> {
  return run(async () => {
    const rows = prices.value.map((p, i) => ({
      model: p.model,
      input: parsePrice(p.input, i + 1, '輸入單價'),
      output: parsePrice(p.output, i + 1, '輸出單價'),
      checked_on: p.checked_on,
    }))
    applySettings(await patchSettings({ prices: rows }))
  })
}

function addPrice(): void {
  prices.value.push({ model: '', input: '', output: '', checked_on: '', stale: false })
}

function askRebuild(): Promise<void> {
  return run(async () => {
    estimate.value = await estimateIndex()
  })
}

function confirmRebuild(): Promise<void> {
  estimate.value = null
  return run(async () => {
    indexStatus.value = await rebuildIndex()
    schedulePoll()
  })
}

function saveKbDir(): Promise<void> {
  confirmKbDir.value = false
  return run(async () => {
    applySettings(await putKbDir(kbDirInput.value.trim()))
    kbDirInput.value = ''
  })
}

function groupCost(group: UsageGroup): string {
  const cost = formatUsd(group.cost_usd)
  return group.unknown_cost_calls > 0 ? `${cost}(${group.unknown_cost_calls} 筆單價不明)` : cost
}

function groupLabel(group: UsageGroup, byPurpose: boolean): string {
  return byPurpose ? (PURPOSE_LABEL[group.key] ?? group.key) : group.key
}
</script>

<template>
  <div class="settings">
    <h1 data-testid="page-title">設定</h1>
    <p v-if="error" class="error" data-testid="error">{{ error }}</p>

    <div class="tabs" role="tablist" aria-label="設定分類" data-testid="settings-tabs">
      <button
        v-for="(t, i) in TABS"
        :id="`tab-${t.id}`"
        :key="t.id"
        ref="tabRefs"
        type="button"
        role="tab"
        :data-testid="`tab-${t.id}`"
        :aria-selected="active === t.id ? 'true' : 'false'"
        :aria-controls="`panel-${t.id}`"
        :tabindex="active === t.id ? 0 : -1"
        @click="select(t.id)"
        @keydown="onTabKeydown($event, i)"
      >
        {{ t.label }}
      </button>
    </div>

    <div
      id="panel-categories"
      role="tabpanel"
      data-testid="panel-categories"
      aria-labelledby="tab-categories"
      tabindex="0"
      v-show="active === 'categories'"
    >
      <CategoryManager />
    </div>

    <div
      id="panel-ai"
      role="tabpanel"
      data-testid="panel-ai"
      aria-labelledby="tab-ai"
      tabindex="0"
      v-show="active === 'ai'"
    >
      <template v-if="settings">
        <section>
          <h2>Gemini 金鑰</h2>
          <p v-if="settings.key.state === 'set'" data-testid="key-state">
            已設定 ····{{ settings.key.last4 }}
          </p>
          <p v-else-if="settings.key.state === 'unreadable'" class="error" data-testid="key-state">
            金鑰無法解開,請重新輸入
          </p>
          <input v-model="keyInput" type="password" autocomplete="off" data-testid="key-input" />
          <button type="button" data-testid="key-save" @click="saveKey">儲存</button>
          <button
            v-if="settings.key.state !== 'unset'"
            type="button"
            data-testid="key-clear"
            @click="confirmClearKey = true"
          >
            清除
          </button>
        </section>

        <section>
          <h2>模型</h2>
          <label>問答 <input v-model="textModel" data-testid="text-model" /></label>
          <label>嵌入 <input v-model="embeddingModel" data-testid="embedding-model" /></label>
          <button type="button" data-testid="models-save" @click="saveModels">儲存</button>
        </section>

        <section>
          <h2>單價(美元/百萬 token)</h2>
          <div class="table-scroll">
          <table>
            <thead>
              <tr>
                <th>模型</th>
                <th>輸入</th>
                <th>輸出</th>
                <th>查價日期</th>
                <th />
              </tr>
            </thead>
            <tbody>
              <tr v-for="(row, i) in prices" :key="i" :data-testid="`price-row-${i}`">
                <td><input v-model="row.model" /></td>
                <td><input v-model="row.input" inputmode="decimal" /></td>
                <td><input v-model="row.output" inputmode="decimal" /></td>
                <td>
                  <input v-model="row.checked_on" placeholder="YYYY-MM-DD" />
                  <span v-if="row.stale" class="stale" data-testid="price-stale">需重查</span>
                </td>
                <td>
                  <button type="button" :data-testid="`price-remove-${i}`" @click="prices.splice(i, 1)">
                    刪除
                  </button>
                </td>
              </tr>
            </tbody>
          </table>
          </div>
          <button type="button" data-testid="price-add" @click="addPrice">新增</button>
          <button type="button" data-testid="prices-save" @click="savePrices">儲存</button>
        </section>
      </template>

    </div>

    <div
      id="panel-usage"
      role="tabpanel"
      data-testid="panel-usage"
      aria-labelledby="tab-usage"
      tabindex="0"
      v-show="active === 'usage'"
    >
      <section v-if="usage && usage.total.calls > 0" data-testid="usage">
        <h2>用量</h2>
        <table>
          <thead>
            <tr>
              <th />
              <th>呼叫</th>
              <th>失敗</th>
              <th>輸入</th>
              <th>輸出</th>
              <th>思考</th>
              <th>費用</th>
            </tr>
          </thead>
          <tbody>
            <template v-for="(groups, section) in { purpose: usage.by_purpose, model: usage.by_model }" :key="section">
              <tr v-for="group in groups" :key="group.key" :data-testid="`usage-${section}-${group.key}`">
                <td>{{ groupLabel(group, section === 'purpose') }}</td>
                <td>{{ group.calls }}</td>
                <td>{{ group.failures }}</td>
                <td>{{ group.input_tokens }}</td>
                <td>{{ group.output_tokens }}</td>
                <td>{{ group.thinking_tokens }}</td>
                <td data-testid="usage-cost">{{ groupCost(group) }}</td>
              </tr>
            </template>
            <tr data-testid="usage-total">
              <td>總計</td>
              <td>{{ usage.total.calls }}</td>
              <td>{{ usage.total.failures }}</td>
              <td>{{ usage.total.input_tokens }}</td>
              <td>{{ usage.total.output_tokens }}</td>
              <td>{{ usage.total.thinking_tokens }}</td>
              <td data-testid="usage-cost">{{ groupCost(usage.total) }}</td>
            </tr>
          </tbody>
        </table>
      </section>

      <p v-if="usage && usage.total.calls === 0" class="empty" data-testid="usage-empty">
        尚無用量紀錄。使用問答或建立索引後,這裡會列出呼叫次數與費用。
      </p>
    </div>

    <div
      id="panel-kb"
      role="tabpanel"
      data-testid="panel-kb"
      aria-labelledby="tab-kb"
      tabindex="0"
      v-show="active === 'kb'"
    >
      <section v-if="indexStatus">
        <h2>索引</h2>
        <p v-if="indexStatus.global.state !== 'ok'" class="error" data-testid="index-global">
          {{ GLOBAL_LABEL[indexStatus.global.state] ?? indexStatus.global.state
          }}<template v-if="indexStatus.global.reason">:{{ indexStatus.global.reason }}</template>
        </p>
        <p v-if="indexStatus.job.running" data-testid="index-progress">
          {{ indexStatus.job.done }}/{{ indexStatus.job.total }}
        </p>
        <button
          type="button"
          :disabled="indexStatus.job.running"
          data-testid="rebuild"
          @click="askRebuild"
        >
          重算索引
        </button>
      </section>

      <section v-if="settings">
        <h2>知識庫位置</h2>
        <p data-testid="kb-path">{{ settings.kb_dir.path }}</p>
        <p data-testid="kb-source">{{ SOURCE_LABEL[settings.kb_dir.source] ?? settings.kb_dir.source }}</p>
        <template v-if="settings.kb_dir.item_count === 0">
          <input v-model="kbDirInput" data-testid="kb-input" />
          <button
            type="button"
            :disabled="!kbDirInput.trim()"
            data-testid="kb-save"
            @click="confirmKbDir = true"
          >
            變更
          </button>
        </template>
      </section>

    </div>

    <div
      id="panel-components"
      role="tabpanel"
      data-testid="panel-components"
      aria-labelledby="tab-components"
      tabindex="0"
      v-show="active === 'components'"
    >
      <ComponentsPanel />
    </div>

    <ConfirmDialog
      v-if="confirmClearKey"
      target="清除金鑰"
      confirm-label="清除"
      @confirm="clearKey"
      @cancel="confirmClearKey = false"
    />
    <ConfirmDialog
      v-if="estimate"
      :target="`${estimate.segments} 段 · ${formatUsd(estimate.cost_usd)}`"
      confirm-label="重算"
      @confirm="confirmRebuild"
      @cancel="estimate = null"
    />
    <ConfirmDialog
      v-if="confirmKbDir"
      :target="kbDirInput.trim()"
      confirm-label="變更"
      @confirm="saveKbDir"
      @cancel="confirmKbDir = false"
    />
  </div>
</template>

<style scoped>
.settings {
  max-width: 52rem;
}
section {
  margin-bottom: 1.5rem;
}
h2 {
  font-size: 16px;
  font-weight: 600;
}
.table-scroll {
  overflow-x: auto;
}
label {
  margin-right: 0.75rem;
}
table {
  border-collapse: collapse;
}
th,
td {
  padding: 0.2rem 0.5rem;
  text-align: left;
}
.stale {
  margin-left: 0.4rem;
  font-size: 0.8rem;
  padding: 0 0.4rem;
  border-radius: 4px;
  background: #fff4d6;
}
.tabs {
  display: flex;
  flex-wrap: wrap;
  gap: 0 1.5rem;
  border-bottom: 1px solid var(--line);
  margin: 0.75rem 0 1.25rem;
}
.tabs [role='tab'] {
  padding: 0.5rem 0;
  border: none;
  border-bottom: 3px solid transparent;
  border-radius: 0;
  background: none;
  color: var(--ink);
  font-size: 15px;
  font-weight: 400;
  margin-bottom: -1px;
}
.tabs [role='tab'][aria-selected='true'] {
  border-bottom-color: var(--accent);
  font-weight: 600;
}
.empty {
  color: var(--muted);
}
</style>

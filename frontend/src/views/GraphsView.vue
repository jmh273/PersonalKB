<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import ConfirmDialog from '../components/ConfirmDialog.vue'
import { deleteGraph, listGraphs } from '../services/graph'
import type { GraphSummary } from '../services/graph'
import { useLibraryStore } from '../stores/library'
import { formatTurnTime } from '../utils/conversation'

// 概念圖首頁(concept-graph-section D4):列出所有有概念圖的分類。
const store = useLibraryStore()
const router = useRouter()
const graphs = ref<GraphSummary[]>([])
const loading = ref(true)
const error = ref('')
const listFailed = ref(false)
const pendingDelete = ref<GraphSummary | null>(null)
// 列動作選單(graph-row-menu):以 category_id 為鍵,同時只開一列
const openMenuId = ref<number | null>(null)

function toggleMenu(id: number): void {
  openMenuId.value = openMenuId.value === id ? null : id
}

// 整列點擊:可讀的列點任何位置都前往該概念圖;讀不到的列不動作;點在連結上交給連結自己導航
function openRow(g: GraphSummary, e: MouseEvent): void {
  if (g.status !== 'ok') return
  if ((e.target as Element | null)?.closest('a')) return
  void router.push(`/graphs/${g.category_id}`)
}

function askDelete(target: GraphSummary): void {
  openMenuId.value = null
  pendingDelete.value = target
}

function messageOf(e: unknown): string {
  return e instanceof Error ? e.message : String(e)
}

async function loadList(): Promise<void> {
  try {
    graphs.value = await listGraphs()
    listFailed.value = false
    error.value = ''
  } catch (e) {
    graphs.value = []
    listFailed.value = true
    error.value = messageOf(e)
  }
}

onMounted(async () => {
  loading.value = true
  await Promise.all([loadList(), store.loadCategories().catch(() => undefined)])
  loading.value = false
})

function timeText(iso: string | null): string {
  return iso === null ? '—' : formatTurnTime(iso)
}

async function confirmDelete(): Promise<void> {
  const target = pendingDelete.value
  pendingDelete.value = null
  if (!target) return
  try {
    await deleteGraph(target.category_id)
  } catch (e) {
    error.value = messageOf(e)
    return
  }
  await Promise.all([loadList(), store.loadCategories().catch(() => undefined)])
}
</script>

<template>
  <div class="graphs">
    <div class="page-head">
      <h1>概念圖</h1>
      <RouterLink to="/import/graph" class="button" data-testid="graphs-import-link">匯入知識圖譜</RouterLink>
    </div>
    <p class="page-desc">每個分類可以有一張概念圖,匯入時選擇分類</p>

    <p v-if="loading" class="status" data-testid="graphs-loading">載入中…</p>
    <template v-else>
      <p v-if="error" class="error" data-testid="error">{{ error }}</p>
      <div v-if="!listFailed && graphs.length === 0" class="status" data-testid="graphs-empty">
        <p>還沒有任何概念圖。</p>
        <RouterLink to="/import/graph" class="button" data-testid="graphs-empty-import">匯入知識圖譜</RouterLink>
      </div>
      <div v-else-if="graphs.length > 0" class="table-wrap">
        <table data-testid="graphs-table">
          <thead>
            <tr>
              <th>分類</th>
              <th>標題</th>
              <th>概念</th>
              <th>關係</th>
              <th>更新時間</th>
              <th>動作</th>
            </tr>
          </thead>
          <tbody>
            <tr
              v-for="g in graphs"
              :key="g.category_id"
              :class="{ clickable: g.status === 'ok' }"
              :data-testid="`graph-row-${g.category_id}`"
              @click="openRow(g, $event)"
            >
              <td>
                <RouterLink
                  v-if="g.status === 'ok'"
                  :to="`/graphs/${g.category_id}`"
                  :data-testid="`graph-view-${g.category_id}`"
                  >{{ g.category_name }}</RouterLink
                >
                <template v-else>{{ g.category_name }}</template>
              </td>
              <template v-if="g.status === 'ok'">
                <td>{{ g.title ?? '(沒有標題)' }}</td>
                <td>{{ g.concepts }}</td>
                <td>{{ g.relations }}</td>
              </template>
              <template v-else>
                <td class="error" :data-testid="`graph-status-${g.category_id}`">{{ g.error }}</td>
                <td>—</td>
                <td>—</td>
              </template>
              <td>{{ timeText(g.updated_at) }}</td>
              <td class="actions">
                <span class="menu" @click.stop>
                  <button
                    type="button"
                    aria-label="更多動作"
                    :aria-expanded="openMenuId === g.category_id"
                    :data-testid="`graph-menu-${g.category_id}`"
                    @click="toggleMenu(g.category_id)"
                  >
                    &#8943;
                  </button>
                  <div v-if="openMenuId === g.category_id" class="menu-body">
                    <RouterLink
                      :to="{ path: '/import/graph', query: { category: String(g.category_id) } }"
                      class="button"
                      :data-testid="`graph-reimport-${g.category_id}`"
                      @click="openMenuId = null"
                      >重新匯入</RouterLink
                    >
                    <button type="button" :data-testid="`graph-delete-${g.category_id}`" @click="askDelete(g)">
                      刪除
                    </button>
                  </div>
                </span>
              </td>
            </tr>
          </tbody>
        </table>
      </div>
    </template>

    <ConfirmDialog
      v-if="pendingDelete"
      :target="`刪除分類「${pendingDelete.category_name}」的概念圖?`"
      confirm-label="刪除"
      @confirm="confirmDelete"
      @cancel="pendingDelete = null"
    />
  </div>
</template>

<style scoped>
/* 標題與入口並排,入口緊接標題、不推到最右(與資料頁標題列一致) */
.page-head {
  display: flex;
  align-items: baseline;
  flex-wrap: wrap;
  column-gap: 0.75rem;
  row-gap: 0.5rem;
}
.page-head h1 {
  margin: 0;
}
.status {
  color: var(--muted);
}
.table-wrap {
  overflow-x: auto;
}
table {
  border-collapse: collapse;
  width: 100%;
}
th,
td {
  text-align: left;
  padding: 0.4rem 0.75rem 0.4rem 0;
  border-bottom: 1px solid var(--line);
  vertical-align: baseline;
}
th {
  font-weight: 600;
  white-space: nowrap;
}
.actions {
  display: flex;
  flex-wrap: wrap;
  align-items: flex-start;
  gap: 0.5rem;
  white-space: nowrap;
}
/* 可讀的列整列可點:手指游標與滑過底色;讀不到的列沒有這個類別 */
tr.clickable {
  cursor: pointer;
}
tr.clickable:hover {
  background: var(--bar);
}
/* 選單在格內往下展開,不用絕對定位:.table-wrap 允許橫向捲動,絕對定位的內容會被它裁切 */
.menu {
  display: inline-flex;
  flex-direction: column;
  gap: 0.25rem;
}
.menu-body {
  display: flex;
  flex-direction: column;
  gap: 0.25rem;
  padding: 0.4rem;
  background: #fff;
  border: 1px solid #d8dee4;
  border-radius: 6px;
}
</style>

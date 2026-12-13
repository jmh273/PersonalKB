<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import Breadcrumb from '../components/Breadcrumb.vue'
import ConceptCard from '../components/ConceptCard.vue'
import ConceptEgoGraph from '../components/ConceptEgoGraph.vue'
import ConceptIndex from '../components/ConceptIndex.vue'
import { getGraph } from '../services/graph'
import type { ConceptGraphRead } from '../services/graph'
import { useLibraryStore } from '../stores/library'
import { buildIndex, initialCenter } from '../utils/conceptGraph'

const NO_GRAPH = '這個分類還沒有概念圖'

const route = useRoute()
const router = useRouter()
const store = useLibraryStore()

const categoryId = computed(() => Number(route.params.id))
const graph = ref<ConceptGraphRead | null>(null)
const loading = ref(true)
const error = ref('')
const noGraph = ref(false)
const current = ref<string | null>(null)
// 頁內歷史(「上一個」);與瀏覽器歷史無關
const history = ref<string[]>([])

const index = computed(() => (graph.value ? buildIndex(graph.value) : null))
const heading = computed(() => {
  const name = store.categories.find((c) => c.id === categoryId.value)?.name
  return name ? `${name} 概念圖` : '概念圖'
})

const categoryName = computed(() => store.categories.find((c) => c.id === categoryId.value)?.name ?? null)

// 切換分類的選項:有概念圖的分類,加上目前分類(名稱已知時),依分類清單順序
const switchOptions = computed(() =>
  store.categories.filter((c) => c.has_graph || c.id === categoryId.value),
)

function switchTo(event: Event): void {
  const id = Number((event.target as HTMLSelectElement).value)
  if (!Number.isInteger(id) || id === categoryId.value) return
  void router.push(`/graphs/${id}`)
}

function queryConcept(): string | null {
  const raw = route.query.concept
  const value = Array.isArray(raw) ? raw[0] : raw
  return value ?? null
}

async function load(): Promise<void> {
  loading.value = true
  error.value = ''
  noGraph.value = false
  try {
    const loaded = await getGraph(categoryId.value)
    graph.value = loaded
    const idx = buildIndex(loaded)
    current.value = initialCenter(idx, loaded.concepts, queryConcept())
    history.value = []
  } catch (e) {
    const message = e instanceof Error ? e.message : String(e)
    graph.value = null
    if (message === NO_GRAPH) noGraph.value = true
    else error.value = message
  } finally {
    loading.value = false
  }
}

onMounted(async () => {
  await Promise.all([load(), store.loadCategories().catch(() => undefined)])
})

// 同一元件實例在 /graphs/1 → /graphs/2 時不會重新掛載:參數變動時清空「上一個」並重載
watch(
  () => route.params.id,
  () => {
    history.value = []
    void load()
  },
)

// 換中心:網址的 concept 以 replace 同步(不新增瀏覽紀錄)
function syncUrl(id: string): void {
  void router.replace({ query: { ...route.query, concept: id } })
}

function select(id: string): void {
  if (!index.value?.byId.has(id) || id === current.value) return
  if (current.value) history.value.push(current.value)
  current.value = id
  syncUrl(id)
}

function back(): void {
  const previous = history.value.pop()
  if (previous === undefined) return
  current.value = previous
  syncUrl(previous)
}

// 網址被外部改成另一個合法概念(例如貼上連結)時跟著換,不記入頁內歷史
watch(
  () => route.query.concept,
  () => {
    const id = queryConcept()
    if (id && id !== current.value && index.value?.byId.has(id)) current.value = id
  },
)
</script>

<template>
  <div class="graph-page">
    <Breadcrumb :current="categoryName ?? '檢視'" root="graphs" />
    <h1 data-testid="graph-heading">{{ heading }}</h1>
    <p v-if="graph?.title" class="subtitle" data-testid="graph-title">{{ graph.title }}</p>
    <select
      v-if="switchOptions.length >= 2"
      class="switch"
      aria-label="切換分類"
      data-testid="graph-switch"
      :value="categoryId"
      @change="switchTo"
    >
      <option v-for="c in switchOptions" :key="c.id" :value="c.id" :selected="c.id === categoryId">
        {{ c.name }}
      </option>
    </select>

    <p v-if="loading" class="status" data-testid="graph-loading">載入中…</p>
    <div v-else-if="noGraph" class="status" data-testid="graph-empty">
      <p>這個分類還沒有概念圖。</p>
      <RouterLink
        :to="{ path: '/import/graph', query: { category: String(categoryId) } }"
        data-testid="graph-import-link"
        >匯入知識圖譜</RouterLink
      >
    </div>
    <p v-else-if="error" class="error" data-testid="graph-error">{{ error }}</p>
    <div v-else-if="graph && index && current" class="graph-layout" data-testid="graph-layout">
      <aside class="pane pane-index">
        <ConceptIndex :concepts="graph.concepts" :index="index" :current-id="current" @select="select" />
      </aside>
      <section class="pane-center">
        <div class="toolbar">
          <button type="button" :disabled="history.length === 0" data-testid="graph-back" @click="back">
            上一個
          </button>
        </div>
        <div class="ego-wrap">
          <ConceptEgoGraph :index="index" :center-id="current" @select="select" />
        </div>
      </section>
      <aside class="pane pane-card">
        <ConceptCard :index="index" :center-id="current" @select="select" />
      </aside>
    </div>
  </div>
</template>

<style scoped>
/* 頁高 = 視窗 − 頂列(約 3rem)− 外層上下內距(3.25rem),多留一點餘裕;
   三欄佔頁面剩下的高度,不再用「視窗 − 一個猜的常數」,免得頁首變高時外層多出一段捲動。 */
.graph-page {
  display: flex;
  flex-direction: column;
  height: calc(100dvh - 6.75rem);
  min-height: 28rem;
}
.subtitle {
  margin: 0 0 0.75rem;
  font-size: 13px;
  color: var(--muted);
}
.switch {
  align-self: flex-start;
  margin: 0 0 0.5rem;
}
.status {
  color: var(--muted);
}
.graph-layout {
  display: grid;
  grid-template-columns: 14rem minmax(0, 1fr) 22rem;
  gap: 1rem;
  flex: 1 1 0;
  min-height: 0;
  margin-top: 0.75rem;
}
.pane {
  min-height: 0;
  min-width: 0;
  overflow-y: auto;
}
.pane-center {
  display: flex;
  flex-direction: column;
  min-height: 0;
  min-width: 0;
}
.toolbar {
  margin-bottom: 0.25rem;
}
.ego-wrap {
  flex: 1 1 0;
  min-height: 0;
}
@media (max-width: 60rem) {
  .graph-page {
    display: block;
    height: auto;
    min-height: 0;
  }
  .graph-layout {
    display: block;
    height: auto;
    min-height: 0;
  }
  .pane-index {
    max-height: 16rem;
    margin-bottom: 1rem;
  }
  .pane-center {
    height: 26rem;
    margin-bottom: 1rem;
  }
  .pane-card {
    overflow-y: visible;
  }
}
</style>

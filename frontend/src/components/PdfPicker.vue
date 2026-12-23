<script setup lang="ts">
// 選擇講義(page-links design D11):預設列同分類的 PDF,可複選,依勾選先後為順序。
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { listItems, type Category, type Item } from '../services/api'

const props = defineProps<{
  categoryId: number
  categories: Category[]
  // 已連結的不列
  excluded: number[]
  busy: boolean
  error: string
}>()
const emit = defineEmits<{ confirm: [documentIds: number[]]; cancel: [] }>()

const all = ref<Item[] | null>(null)
const loadError = ref('')
// '' = 全部
const category = ref<number | ''>(props.categoryId)
const chosen = ref<number[]>([])

const shown = computed(() =>
  (all.value ?? []).filter(
    (item) =>
      item.kind === 'document' &&
      item.doc_type === 'pdf' &&
      !props.excluded.includes(item.id) &&
      (category.value === '' || item.category_id === category.value),
  ),
)

function onKeydown(event: KeyboardEvent): void {
  if (event.key === 'Escape') emit('cancel')
}

onMounted(async () => {
  window.addEventListener('keydown', onKeydown)
  try {
    all.value = await listItems()
  } catch (e) {
    loadError.value = e instanceof Error ? e.message : String(e)
  }
})
onBeforeUnmount(() => window.removeEventListener('keydown', onKeydown))
</script>

<template>
  <div class="dialog-backdrop" @click.self="emit('cancel')">
    <div class="dialog" role="dialog" aria-modal="true" aria-label="連結講義">
      <select v-model="category" aria-label="分類" data-testid="picker-category">
        <option value="">全部</option>
        <option v-for="c in categories" :key="c.id" :value="c.id">{{ c.name }}</option>
      </select>
      <ul v-if="shown.length">
        <li v-for="item in shown" :key="item.id">
          <label>
            <input
              v-model="chosen"
              type="checkbox"
              :value="item.id"
              :data-testid="`picker-${item.id}`"
            />
            {{ item.title }}
          </label>
        </li>
      </ul>
      <p v-else-if="all" data-testid="picker-empty">沒有 PDF</p>
      <p v-if="error || loadError" class="error" data-testid="picker-error">
        {{ error || loadError }}
      </p>
      <div class="actions">
        <button
          type="button"
          class="primary"
          data-testid="picker-ok"
          :disabled="busy || !chosen.length"
          @click="emit('confirm', [...chosen])"
        >
          連結
        </button>
        <button type="button" data-testid="picker-cancel" @click="emit('cancel')">取消</button>
      </div>
    </div>
  </div>
</template>

<style scoped>
.dialog-backdrop {
  position: fixed;
  inset: 0;
  background: rgba(0, 0, 0, 0.35);
  display: flex;
  align-items: center;
  justify-content: center;
  z-index: 100;
}
.dialog {
  display: flex;
  flex-direction: column;
  gap: 0.75rem;
  background: #fff;
  padding: 1rem 1.25rem;
  border-radius: 8px;
  width: min(28rem, 90vw);
  max-height: 80vh;
}
ul {
  list-style: none;
  margin: 0;
  padding: 0;
  overflow-y: auto;
}
li label {
  display: flex;
  gap: 0.5rem;
  align-items: baseline;
  padding: 0.25rem 0;
  word-break: break-all;
}
.actions {
  display: flex;
  gap: 0.5rem;
  justify-content: flex-end;
}
p {
  margin: 0;
}
</style>

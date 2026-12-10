<script setup lang="ts">
import { ref } from 'vue'
import { useLibraryStore } from '../stores/library'
import type { Category } from '../services/api'
import ConfirmDialog from './ConfirmDialog.vue'

const props = withDefaults(defineProps<{ selectedId: number | null; showError?: boolean }>(), {
  showError: true,
})
const emit = defineEmits<{ select: [id: number | null] }>()

const store = useLibraryStore()
const newName = ref('')
const renamingId = ref<number | null>(null)
const renameDraft = ref('')
const pendingDelete = ref<Category | null>(null)

async function add(): Promise<void> {
  const name = newName.value.trim()
  if (!name) return
  const created = await store.addCategory(name)
  if (created) newName.value = ''
}

function startRename(category: Category): void {
  renamingId.value = category.id
  renameDraft.value = category.name
}

async function commitRename(): Promise<void> {
  const id = renamingId.value
  const name = renameDraft.value.trim()
  if (id === null || !name) return
  const done = await store.renameCategory(id, name)
  if (done) renamingId.value = null
}

async function confirmDelete(): Promise<void> {
  const target = pendingDelete.value
  pendingDelete.value = null
  if (!target) return
  const wasSelected = props.selectedId === target.id
  const deleted = await store.removeCategory(target.id)
  if (deleted && wasSelected) emit('select', null)
}
</script>

<template>
  <nav class="categories">
    <ul>
      <li :class="{ selected: selectedId === null }">
        <button type="button" data-testid="category-all" class="name" @click="emit('select', null)">
          全部
        </button>
      </li>
      <li
        v-for="category in store.categories"
        :key="category.id"
        :class="{ selected: selectedId === category.id }"
        :data-testid="`category-${category.id}`"
      >
        <template v-if="renamingId === category.id">
          <input
            v-model="renameDraft"
            data-testid="rename-input"
            @keydown.enter="commitRename"
            @keydown.esc="renamingId = null"
          />
          <button type="button" data-testid="rename-commit" @click="commitRename">確定</button>
        </template>
        <template v-else>
          <button type="button" class="name" @click="emit('select', category.id)">
            {{ category.name }}
            <span v-if="category.item_count > 0" class="count">{{ category.item_count }}</span>
          </button>
          <button type="button" data-testid="rename-btn" @click="startRename(category)">改名</button>
          <button type="button" data-testid="delete-btn" @click="pendingDelete = category">刪除</button>
        </template>
      </li>
    </ul>
    <form class="add" @submit.prevent="add">
      <input v-model="newName" data-testid="new-category" placeholder="新分類" />
      <button type="submit" data-testid="add-category">新增</button>
    </form>
    <p v-if="showError && store.error" class="error" data-testid="error">{{ store.error }}</p>
    <ConfirmDialog
      v-if="pendingDelete"
      :target="pendingDelete.name"
      confirm-label="刪除"
      @confirm="confirmDelete"
      @cancel="pendingDelete = null"
    />
  </nav>
</template>

<style scoped>
ul {
  list-style: none;
  margin: 0 0 0.75rem;
  padding: 0;
}
li {
  display: flex;
  gap: 0.25rem;
  align-items: center;
  padding: 0.15rem 0.25rem;
}
li.selected {
  background: #eaf2ff;
}
.name {
  flex: 1;
  text-align: left;
  background: none;
  border: none;
  padding: 0.2rem;
}
.count {
  color: #6b7280;
  margin-left: 0.4rem;
}
.add {
  display: flex;
  gap: 0.25rem;
}
.add input {
  flex: 1;
  min-width: 0;
}
</style>

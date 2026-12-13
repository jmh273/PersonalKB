<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { useLibraryStore } from '../stores/library'
import type { Category } from '../services/api'
import ConfirmDialog from './ConfirmDialog.vue'

const store = useLibraryStore()
const newName = ref('')
const renamingId = ref<number | null>(null)
const renameDraft = ref('')
const pendingDelete = ref<Category | null>(null)

onMounted(() => {
  void store.load()
})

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
  await store.removeCategory(target.id)
}
</script>

<template>
  <div class="category-manager">
    <ul>
      <li
        v-for="category in store.categories"
        :key="category.id"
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
          <span class="name">{{ category.name }}</span>
          <span v-if="category.item_count > 0" class="count">{{ category.item_count }}</span>
          <button type="button" data-testid="rename-btn" @click="startRename(category)">改名</button>
          <button type="button" data-testid="delete-btn" @click="pendingDelete = category">刪除</button>
        </template>
      </li>
    </ul>
    <form class="add" @submit.prevent="add">
      <input v-model="newName" data-testid="new-category" placeholder="新分類" />
      <button type="submit" data-testid="add-category">新增</button>
    </form>
    <p v-if="store.error" class="error" data-testid="error">{{ store.error }}</p>
    <ConfirmDialog
      v-if="pendingDelete"
      :target="pendingDelete.name"
      confirm-label="刪除"
      @confirm="confirmDelete"
      @cancel="pendingDelete = null"
    />
  </div>
</template>

<style scoped>
ul {
  list-style: none;
  margin: 0 0 0.75rem;
  padding: 0;
}
li {
  display: flex;
  flex-wrap: wrap;
  gap: 0.5rem;
  align-items: center;
  padding: 0.25rem 0;
  border-bottom: 1px solid var(--line);
}
.name {
  flex: 1;
}
.count {
  color: var(--muted);
}
.add {
  display: flex;
  gap: 0.25rem;
  max-width: 24rem;
}
.add input {
  flex: 1;
  min-width: 0;
}
</style>

<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { useItemsStore } from './stores/items'

const title = '個人知識庫'
const draft = ref('')
const items = useItemsStore()

onMounted(() => {
  void items.load()
})

async function add(): Promise<void> {
  const name = draft.value.trim()
  if (!name) return
  await items.add(name)
  draft.value = ''
}
</script>

<template>
  <main>
    <h1>{{ title }}</h1>
    <p data-testid="version">v{{ items.version }}</p>
    <form @submit.prevent="add">
      <input v-model="draft" data-testid="item-name" placeholder="name" />
      <button type="submit" data-testid="item-add">add</button>
    </form>
    <ul>
      <li v-for="item in items.items" :key="item.id">{{ item.name }}</li>
    </ul>
  </main>
</template>

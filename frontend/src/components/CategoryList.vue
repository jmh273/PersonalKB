<script setup lang="ts">
import { useLibraryStore } from '../stores/library'

defineProps<{ selectedId: number | null }>()
const emit = defineEmits<{ select: [id: number | null] }>()

const store = useLibraryStore()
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
        <button type="button" class="name" @click="emit('select', category.id)">
          {{ category.name }}
          <span v-if="category.item_count > 0" class="count">{{ category.item_count }}</span>
        </button>
      </li>
    </ul>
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
</style>

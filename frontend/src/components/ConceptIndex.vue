<script setup lang="ts">
import { computed, ref } from 'vue'
import type { GraphConcept } from '../services/graph'
import { degreeOf, filterConcepts, groupByTopic, type GraphIndex } from '../utils/conceptGraph'

// 概念圖頁左欄:搜尋框＋依主題分組的概念清單。
const props = defineProps<{ concepts: GraphConcept[]; index: GraphIndex; currentId: string | null }>()
const emit = defineEmits<{ select: [id: string] }>()

const query = ref('')
const groups = computed(() => groupByTopic(filterConcepts(props.concepts, query.value), props.index))
</script>

<template>
  <div class="concept-index" data-testid="concept-index">
    <input
      v-model="query"
      type="search"
      class="search"
      placeholder="搜尋概念"
      aria-label="搜尋概念"
      data-testid="concept-search"
    />
    <p v-if="groups.length === 0" class="empty" data-testid="concept-no-match">沒有符合的概念</p>
    <section v-for="group in groups" :key="group.topic" class="topic" data-testid="concept-topic">
      <h2 class="topic-name">{{ group.topic }}({{ group.concepts.length }})</h2>
      <button
        v-for="concept in group.concepts"
        :key="concept.id"
        type="button"
        class="item"
        :class="{ current: concept.id === currentId }"
        :aria-current="concept.id === currentId ? 'true' : undefined"
        :data-testid="`concept-item-${concept.id}`"
        @click="emit('select', concept.id)"
      >
        <span class="label">{{ concept.label }}</span>
        <span class="deg">{{ degreeOf(index, concept.id) }}</span>
      </button>
    </section>
  </div>
</template>

<style scoped>
.search {
  box-sizing: border-box;
  width: 100%;
  margin-bottom: 0.5rem;
}
.empty {
  color: var(--muted);
}
.topic-name {
  margin: 0.75rem 0 0.25rem;
  font-size: 13px;
  font-weight: 600;
  color: var(--muted);
}
.item {
  display: flex;
  justify-content: space-between;
  gap: 0.5rem;
  width: 100%;
  padding: 0.2rem 0.25rem;
  border: 0;
  border-bottom: 1px solid transparent;
  background: transparent;
  text-align: left;
  font-size: 14px;
}
.item:hover {
  background: var(--bar);
}
.item.current .label {
  font-weight: 700;
  text-decoration: underline;
  text-decoration-color: var(--muted);
  text-underline-offset: 3px;
}
.label {
  min-width: 0;
  overflow-wrap: anywhere;
}
.deg {
  flex: none;
  color: var(--muted);
  font-size: 12px;
}
</style>

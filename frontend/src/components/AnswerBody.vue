<script setup lang="ts">
import { computed } from 'vue'
import type { Source } from '../services/ask'
import { sourceLink, splitAnswer } from '../utils/citations'

const props = defineProps<{ answer: string; sources: Source[] }>()

const parts = computed(() =>
  splitAnswer(props.answer).map((part) => {
    if (part.kind === 'text') return part
    const source = props.sources.find((s) => s.code === part.n)
    return { ...part, to: source ? sourceLink(source) : null }
  }),
)
</script>

<template>
  <p class="answer" data-testid="answer-body">
    <template v-for="(part, i) in parts" :key="i">
      <template v-if="part.kind === 'text'">{{ part.text }}</template>
      <RouterLink
        v-else-if="part.to"
        :to="part.to"
        class="code"
        :data-testid="`code-S${part.n}`"
        >S{{ part.n }}</RouterLink
      >
      <span v-else class="code">S{{ part.n }}</span>
    </template>
  </p>
</template>

<style scoped>
.answer {
  white-space: pre-wrap;
  line-height: 1.7;
}
.code {
  font-size: 0.8rem;
  vertical-align: super;
  margin: 0 0.1rem;
}
</style>

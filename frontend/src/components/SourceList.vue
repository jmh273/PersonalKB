<script setup lang="ts">
import type { Source } from '../services/ask'
import { sourceLink, sourceLocation } from '../utils/citations'
import { formatMs } from '../utils/format'
import SourceAnchor from './SourceAnchor.vue'

defineProps<{ sources: Source[] }>()
</script>

<template>
  <ol class="sources" data-testid="source-list">
    <li v-for="source in sources" :key="source.code" :data-testid="`source-${source.code}`">
      <SourceAnchor :link="sourceLink(source)" class="title" data-testid="source-title">{{
        source.title
      }}</SourceAnchor>
      <span
        v-if="source.kind === 'recording' && source.timed && source.start_ms !== null"
        class="time"
        data-testid="source-time"
        >{{ formatMs(source.start_ms) }}</span
      >
      <span v-if="sourceLocation(source)" class="time" data-testid="source-location">{{
        sourceLocation(source)
      }}</span>
      <p class="excerpt">{{ source.excerpt }}</p>
    </li>
  </ol>
</template>

<style scoped>
.sources {
  padding-left: 1.5rem;
}
li {
  margin-bottom: 0.6rem;
}
.title {
  color: inherit;
  font-weight: 600;
}
.time {
  margin-left: 0.5rem;
  color: #6b7280;
  font-variant-numeric: tabular-nums;
}
.excerpt {
  margin: 0.15rem 0 0;
  color: #57606a;
}
</style>

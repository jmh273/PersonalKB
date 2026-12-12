<script setup lang="ts">
import type { Source, StoredSource } from '../services/ask'
import { sourceLink, sourceLocation } from '../utils/citations'
import { formatMs } from '../utils/format'
import SourceAnchor from './SourceAnchor.vue'

defineProps<{ sources: (Source | StoredSource)[] }>()

// 未帶 available 視為可用(新鮮回答);已刪除的項目沒有連結
function linkOf(source: Source | StoredSource) {
  if (source.item_id === null || ('available' in source && source.available === false)) return null
  return sourceLink({ ...source, item_id: source.item_id })
}

// 位置文字不依賴 item_id(已刪除的項目也照顯示快照的位置)
function locationOf(source: Source | StoredSource): string {
  return sourceLocation({ ...source, item_id: source.item_id ?? 0 })
}
</script>

<template>
  <ol class="sources" data-testid="source-list">
    <li v-for="source in sources" :key="source.code" :data-testid="`source-${source.code}`">
      <SourceAnchor
        v-if="linkOf(source)"
        :link="linkOf(source)!"
        class="title"
        data-testid="source-title"
        >{{ source.title }}</SourceAnchor
      >
      <template v-else>
        <span class="title" data-testid="source-title">{{ source.title }}</span>
        <span class="time" data-testid="source-deleted">(項目已刪除)</span>
      </template>
      <span
        v-if="source.kind === 'recording' && source.timed && source.start_ms !== null"
        class="time"
        data-testid="source-time"
        >{{ formatMs(source.start_ms) }}</span
      >
      <span v-if="locationOf(source)" class="time" data-testid="source-location">{{
        locationOf(source)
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

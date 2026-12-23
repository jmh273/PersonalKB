<script setup lang="ts">
import { computed } from 'vue'
import type { RecognitionItem } from '../services/recognition'

// 一個項目的辨識狀態;清單與檢視頁共用。完成的項目不在狀態裡,就不會有這個元件。
const props = defineProps<{ entry: RecognitionItem }>()

const label = computed(() => {
  const e = props.entry
  if (e.state === 'queued' || e.state === 'running') return `辨識中 ${e.done}/${e.total}`
  if (e.reason) return e.reason
  return e.state === 'failed' ? '辨識失敗' : '等待辨識'
})
</script>

<template>
  <RouterLink
    v-if="entry.needs_component"
    :to="{ path: '/settings', query: { tab: 'components' } }"
    class="recognition"
    data-testid="tag-recognition"
    >{{ label }}</RouterLink
  >
  <span v-else class="recognition" data-testid="tag-recognition">{{ label }}</span>
</template>

<style scoped>
.recognition {
  font-size: 0.8rem;
  padding: 0 0.4rem;
  border-radius: 4px;
  background: #fff4d6;
  color: inherit;
}
</style>

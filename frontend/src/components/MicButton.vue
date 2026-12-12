<script setup lang="ts">
import { computed } from 'vue'
import { MAX_SECONDS, type SpeechInput } from '../composables/useSpeechInput'
import { formatDuration } from '../utils/format'

const props = defineProps<{ speech: SpeechInput; disabled?: boolean }>()

const state = computed(() => props.speech.state.value)
const label = computed(() =>
  state.value === 'listening' || state.value === 'recording' ? '停止' : '語音輸入',
)
const buttonDisabled = computed(
  () => props.disabled === true || state.value === 'unavailable' || state.value === 'transcribing',
)
// 狀態以文字表達,不用強調色(app-shell 視覺基準)
const status = computed(() => {
  switch (state.value) {
    case 'listening':
      return '聆聽中…'
    case 'recording':
      return `${formatDuration(props.speech.elapsed.value)} / ${formatDuration(MAX_SECONDS)}`
    case 'transcribing':
      return '轉寫中…'
    default:
      return ''
  }
})
</script>

<template>
  <div class="mic">
    <button type="button" :disabled="buttonDisabled" data-testid="mic-button" @click="speech.toggle()">
      {{ label }}
    </button>
    <span v-if="status" class="note" data-testid="mic-status">{{ status }}</span>
    <span v-if="speech.reason.value" class="note" data-testid="mic-reason">{{
      speech.reason.value
    }}</span>
    <RouterLink
      v-if="state === 'unavailable' && speech.needsSettings.value"
      to="/settings?tab=ai"
      class="note"
      data-testid="mic-settings-link"
      >前往設定頁</RouterLink
    >
  </div>
</template>

<style scoped>
.mic {
  display: flex;
  flex-wrap: wrap;
  align-items: flex-start;
  gap: 0.5rem;
}
.mic button {
  white-space: nowrap;
}
.note {
  /* 與按鈕文字首行對齊(按鈕上下 padding 與邊框約 0.35rem) */
  padding-top: 0.3rem;
}
.note {
  color: var(--muted);
  font-size: 0.85rem;
}
</style>

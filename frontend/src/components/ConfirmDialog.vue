<script setup lang="ts">
import { onBeforeUnmount, onMounted } from 'vue'

// 確認／取消;不放說明句子。target 是要確認的對象名稱,confirmLabel 是動作字樣。
withDefaults(defineProps<{ target?: string; confirmLabel?: string }>(), {
  target: '',
  confirmLabel: '確認',
})
const emit = defineEmits<{ confirm: []; cancel: [] }>()

function onKeydown(event: KeyboardEvent): void {
  if (event.key === 'Escape') emit('cancel')
}

onMounted(() => window.addEventListener('keydown', onKeydown))
onBeforeUnmount(() => window.removeEventListener('keydown', onKeydown))
</script>

<template>
  <div class="dialog-backdrop" @click.self="emit('cancel')">
    <div class="dialog" role="dialog" aria-modal="true">
      <p v-if="target" class="dialog-target" data-testid="confirm-target">{{ target }}</p>
      <div class="dialog-actions">
        <button type="button" data-testid="confirm-ok" class="danger" @click="emit('confirm')">
          {{ confirmLabel }}
        </button>
        <button type="button" data-testid="confirm-cancel" @click="emit('cancel')">取消</button>
      </div>
    </div>
  </div>
</template>

<style scoped>
.dialog-backdrop {
  position: fixed;
  inset: 0;
  background: rgba(0, 0, 0, 0.35);
  display: flex;
  align-items: center;
  justify-content: center;
  z-index: 100;
}
.dialog {
  background: #fff;
  padding: 1rem 1.25rem;
  border-radius: 8px;
  min-width: 16rem;
}
.dialog-target {
  margin: 0 0 1rem;
  font-weight: 600;
  word-break: break-all;
}
.dialog-actions {
  display: flex;
  gap: 0.5rem;
  justify-content: flex-end;
}
</style>

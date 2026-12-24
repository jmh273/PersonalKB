<script setup lang="ts">
// 匯入來源:選擇視窗可用時兩顆按鈕,否則路徑輸入框(import-source-picker design D6)。
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { HttpError } from '../services/http'
import { getPickerAvailability, pickSource } from '../services/sourcePicker'
import type { PickerAvailability, PickKind, PickMode } from '../services/sourcePicker'

const props = defineProps<{
  kind: PickKind
  // 上次讀取成功的位置:選擇視窗的起始位置,也是輸入框的預填值
  last: string
  // 目前清單的資料夾;沒有清單為 null
  source: string | null
  // 頁面正在做會重新讀取清單的事(讀取、匯入、更新)
  disabled: boolean
}>()

// waiting:選擇視窗開著(等使用者選檔)與否;這段時間頁面要停用匯入與更新
const emit = defineEmits<{ pick: [paths: string[]]; waiting: [value: boolean] }>()

const availability = ref<PickerAvailability | null>(null)
// 開啟被拒或失敗之後,本頁改用輸入框
const fallback = ref(false)
const waiting = ref(false)
const error = ref('')
const path = ref(props.last)
let controller: AbortController | null = null

watch(
  () => props.last,
  (value) => (path.value = value),
)

// 查詢中先顯示停用的按鈕,避免版面跳動
const useInput = computed(() => fallback.value || availability.value?.available === false)
const note = computed(() =>
  availability.value?.reason === 'server'
    ? '填 NAS(伺服器)上看得到的檔案或資料夾路徑,不是你這台電腦的路徑'
    : '填執行本程式的電腦上的檔案或資料夾路徑',
)
const buttonsDisabled = computed(
  () => props.disabled || waiting.value || availability.value === null,
)

onMounted(async () => {
  try {
    availability.value = await getPickerAvailability()
  } catch {
    availability.value = { available: false, reason: null }
  }
})

// 離開頁面:中止要求,後端看到斷線就關掉視窗
onBeforeUnmount(() => controller?.abort())

// 停用的送出鈕在瀏覽器裡本來就擋得住 Enter;這裡再擋一次
function submit(): void {
  if (!props.disabled) emit('pick', [path.value])
}

async function choose(mode: PickMode): Promise<void> {
  const current = new AbortController()
  controller = current
  waiting.value = true
  emit('waiting', true)
  error.value = ''
  try {
    const paths = await pickSource(props.kind, mode, props.last, current.signal)
    // 取消:什麼都不做
    if (paths.length > 0 && !current.signal.aborted) emit('pick', paths)
  } catch (e) {
    if (current.signal.aborted) return
    if (e instanceof HttpError) {
      error.value = e.message
      if (e.status === 403 || e.status === 500) fallback.value = true
    } else {
      error.value = '選擇視窗已中斷,請再試一次'
    }
  } finally {
    waiting.value = false
    emit('waiting', false)
  }
}
</script>

<template>
  <div class="source">
    <form v-if="useInput" class="row" @submit.prevent="submit">
      <input v-model="path" data-testid="path-input" size="60" />
      <button type="submit" data-testid="read-btn" :disabled="disabled">讀取</button>
    </form>
    <div v-else class="row">
      <button type="button" data-testid="pick-files" :disabled="buttonsDisabled" @click="choose('files')">
        選擇檔案
      </button>
      <button type="button" data-testid="pick-folder" :disabled="buttonsDisabled" @click="choose('folder')">
        選擇資料夾
      </button>
    </div>
    <p v-if="useInput" class="note" data-testid="path-note">{{ note }}</p>
    <p v-if="waiting" class="note" data-testid="pick-waiting">
      請在跳出的視窗選擇;沒看到時請看工作列
    </p>
    <p v-if="error" class="error" data-testid="pick-error">{{ error }}</p>
    <p v-if="!useInput && source !== null" class="note" data-testid="source-dir">{{ source }}</p>
  </div>
</template>

<style scoped>
.source {
  margin-bottom: 1rem;
}
.row {
  display: flex;
  flex-wrap: wrap;
  gap: 0.5rem;
}
.row input {
  flex: 1 1 auto;
  min-width: 0;
  max-width: 40rem;
}
.note {
  margin: 0.25rem 0 0;
  font-size: 13px;
  color: var(--muted);
  overflow-wrap: anywhere;
}
</style>

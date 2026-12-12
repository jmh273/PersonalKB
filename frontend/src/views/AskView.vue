<script setup lang="ts">
import { nextTick, onMounted, ref } from 'vue'
import ConversationList from '../components/ConversationList.vue'
import ConversationTurn from '../components/ConversationTurn.vue'
import MicButton from '../components/MicButton.vue'
import { defaultSpeechEnv, useSpeechInput, type SpeechEnv } from '../composables/useSpeechInput'
import { listCategories, type Category } from '../services/api'
import { ask, type Turn } from '../services/ask'
import { getConversation } from '../services/conversations'
import { appendTranscript, restoreScope } from '../utils/conversation'

// 測試注入 fake 環境;正式使用時取瀏覽器的真實環境
const props = defineProps<{ speechEnv?: SpeechEnv }>()

const question = ref('')
const scope = ref<'all' | 'some'>('all')
const selected = ref<number[]>([])
const categories = ref<Category[]>([])
const busy = ref(false)
const error = ref('')
const needCategory = ref(false)
const scopeDropped = ref(false)
const conversationId = ref<number | null>(null)
const turns = ref<Turn[]>([])
const pending = ref<{ question: string; scopeNames: string[] | null } | null>(null)
const list = ref<InstanceType<typeof ConversationList> | null>(null)
const bottom = ref<HTMLElement | null>(null)

// 語音結果只填入輸入框,不自動送出:原文 + 辨識文字
let speechBase: string | null = null
const speech = useSpeechInput(props.speechEnv ?? defaultSpeechEnv(), (text, final) => {
  if (speechBase === null) speechBase = question.value
  question.value = appendTranscript(speechBase, text)
  if (final) speechBase = null
})

onMounted(async () => {
  try {
    categories.value = await listCategories()
  } catch (e) {
    error.value = e instanceof Error ? e.message : String(e)
  }
})

async function scrollToBottom(): Promise<void> {
  await nextTick()
  bottom.value?.scrollIntoView?.({ block: 'end' })
}

function message(e: unknown): string {
  return e instanceof Error ? e.message : String(e)
}

async function submit(): Promise<void> {
  // 聆聽中按送出:先停止辨識,讓已出的字併入輸入框
  if (speech.state.value === 'listening') speech.toggle()
  const text = question.value.trim()
  if (!text || busy.value) return
  needCategory.value = false
  if (scope.value === 'some' && selected.value.length === 0) {
    needCategory.value = true
    return
  }
  const categoryIds = scope.value === 'all' ? null : [...selected.value]
  busy.value = true
  error.value = ''
  scopeDropped.value = false
  pending.value = {
    question: text,
    scopeNames:
      categoryIds === null
        ? null
        : categories.value.filter((c) => categoryIds.includes(c.id)).map((c) => c.name),
  }
  question.value = ''
  void scrollToBottom()
  try {
    // 新對話第一題不傳第三個參數
    const answer =
      conversationId.value === null
        ? await ask(text, categoryIds)
        : await ask(text, categoryIds, conversationId.value)
    conversationId.value = answer.conversation_id
    turns.value = [...turns.value, answer.turn]
    pending.value = null
    void list.value?.refresh()
    void scrollToBottom()
  } catch (e) {
    pending.value = null
    question.value = text
    error.value = message(e)
  } finally {
    busy.value = false
  }
}

function newConversation(): void {
  if (busy.value) return
  conversationId.value = null
  turns.value = []
  pending.value = null
  error.value = ''
  scopeDropped.value = false
  scope.value = 'all'
  selected.value = []
}

async function selectConversation(id: number): Promise<void> {
  if (busy.value) return
  try {
    const conversation = await getConversation(id)
    conversationId.value = conversation.id
    turns.value = conversation.turns
    pending.value = null
    error.value = ''
    const last = conversation.turns.at(-1)
    const restored = restoreScope(
      last ? last.category_ids : null,
      categories.value.map((c) => c.id),
    )
    scope.value = restored.scope
    selected.value = restored.selected
    scopeDropped.value = restored.dropped
    void scrollToBottom()
  } catch (e) {
    error.value = message(e)
  }
}

function onDeleted(id: number): void {
  if (id === conversationId.value) newConversation()
}
</script>

<template>
  <div class="ask">
    <h1 data-testid="page-title">問答</h1>
    <div class="columns">
      <aside class="left">
        <ConversationList
          ref="list"
          :selected-id="conversationId"
          :disabled="busy"
          @select="selectConversation"
          @new="newConversation"
          @deleted="onDeleted"
        />
      </aside>
      <section class="right">
        <div class="turns" data-testid="turns">
          <ConversationTurn v-for="turn in turns" :key="turn.id" :question="turn.question" :turn="turn" />
          <ConversationTurn
            v-if="pending"
            :question="pending.question"
            :turn="null"
            :scope-names="pending.scopeNames"
          />
          <div ref="bottom" />
        </div>
        <form class="composer" @submit.prevent="submit">
          <p v-if="error" class="error" data-testid="error">{{ error }}</p>
          <div class="scope">
            <label
              ><input v-model="scope" type="radio" value="all" data-testid="scope-all" />全部</label
            >
            <label
              ><input
                v-model="scope"
                type="radio"
                value="some"
                data-testid="scope-some"
              />指定分類</label
            >
            <template v-if="scope === 'some'">
              <label v-for="category in categories" :key="category.id">
                <input
                  v-model="selected"
                  type="checkbox"
                  :value="category.id"
                  :data-testid="`scope-category-${category.id}`"
                />{{ category.name }}
              </label>
            </template>
          </div>
          <p v-if="scopeDropped" class="muted" data-testid="scope-dropped">
            上一輪選的分類已不存在,已改為全部
          </p>
          <p v-if="needCategory" class="error" data-testid="need-category">請選擇分類</p>
          <textarea
            v-model="question"
            rows="3"
            :readonly="speech.state.value === 'listening'"
            data-testid="question"
          />
          <div class="actions">
            <button type="submit" class="primary nowrap" :disabled="busy" data-testid="submit">送出</button>
            <MicButton :speech="speech" :disabled="busy" />
          </div>
          <p v-if="speech.state.value !== 'unavailable'" class="muted privacy" data-testid="mic-privacy">
            語音會送到外部服務轉成文字:瀏覽器內建辨識送到瀏覽器廠商(Chrome 為 Google、Edge 為微軟),不支援時改送 Gemini;本系統不保存錄音。
          </p>
        </form>
      </section>
    </div>
  </div>
</template>

<style scoped>
.ask {
  flex: 1 1 0;
  min-height: 0;
  display: flex;
  flex-direction: column;
}
.columns {
  flex: 1 1 0;
  min-height: 0;
  display: grid;
  grid-template-columns: 15rem minmax(0, 1fr);
  grid-template-rows: minmax(0, 1fr);
  gap: 1.5rem;
  align-items: stretch;
}
.left,
.right {
  min-width: 0;
  min-height: 0;
  display: flex;
  flex-direction: column;
}
.turns {
  flex: 1 1 0;
  min-height: 0;
  overflow-y: auto;
}
.composer {
  flex: none;
  background: #fff;
  border-top: 1px solid #d5dce1;
  padding-top: 0.5rem;
}
textarea {
  width: 100%;
  box-sizing: border-box;
}
.scope {
  display: flex;
  flex-wrap: wrap;
  gap: 0.75rem;
  margin: 0 0 0.5rem;
}
.actions {
  display: flex;
  gap: 0.5rem;
  align-items: flex-start;
  margin-top: 0.5rem;
}
.nowrap {
  white-space: nowrap;
}
.muted {
  color: var(--muted);
}
.privacy {
  font-size: 0.85rem;
  margin: 0.5rem 0 0;
}
@media (max-width: 640px) {
  .ask,
  .left,
  .right {
    display: block;
  }
  .columns {
    grid-template-columns: minmax(0, 1fr);
    grid-template-rows: none;
  }
  .turns {
    overflow-y: visible;
  }
}
</style>

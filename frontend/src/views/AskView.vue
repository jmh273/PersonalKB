<script setup lang="ts">
import { onMounted, ref } from 'vue'
import AnswerBody from '../components/AnswerBody.vue'
import SourceList from '../components/SourceList.vue'
import { listCategories, type Category } from '../services/api'
import { ask, type AskResult } from '../services/ask'
import { formatUsd } from '../utils/money'

const question = ref('')
const scope = ref<'all' | 'some'>('all')
const selected = ref<number[]>([])
const categories = ref<Category[]>([])
const busy = ref(false)
const error = ref('')
const needCategory = ref(false)
const result = ref<AskResult | null>(null)
const costOpen = ref(false)

onMounted(async () => {
  try {
    categories.value = await listCategories()
  } catch (e) {
    error.value = e instanceof Error ? e.message : String(e)
  }
})

async function submit(): Promise<void> {
  const text = question.value.trim()
  if (!text || busy.value) return
  needCategory.value = false
  if (scope.value === 'some' && selected.value.length === 0) {
    needCategory.value = true
    return
  }
  busy.value = true
  error.value = ''
  result.value = null
  costOpen.value = false
  try {
    const answer = await ask(text, scope.value === 'all' ? null : [...selected.value])
    result.value = answer
    // 被擋下的回答仍花了錢:費用直接攤開
    costOpen.value = answer.status === 'blocked'
  } catch (e) {
    error.value = e instanceof Error ? e.message : String(e)
  } finally {
    busy.value = false
  }
}
</script>

<template>
  <div class="ask">
    <h1 data-testid="page-title">問答</h1>
    <form @submit.prevent="submit">
      <textarea v-model="question" rows="3" data-testid="question" />
      <div class="scope">
        <label><input v-model="scope" type="radio" value="all" data-testid="scope-all" />全部</label>
        <label
          ><input v-model="scope" type="radio" value="some" data-testid="scope-some" />指定分類</label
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
      <p v-if="needCategory" class="error" data-testid="need-category">請選擇分類</p>
      <button type="submit" class="primary" :disabled="busy" data-testid="submit">送出</button>
    </form>

    <p v-if="error" class="error" data-testid="error">{{ error }}</p>

    <section v-if="result" class="result">
      <template v-if="result.status === 'answered' && result.answer !== null">
        <AnswerBody :answer="result.answer" :sources="result.sources" />
        <SourceList :sources="result.sources" />
      </template>
      <p v-else-if="result.status === 'not_found'" data-testid="not-found">
        知識庫裡找不到相關內容
      </p>
      <p v-else-if="result.status === 'blocked'" class="error" data-testid="blocked">
        {{ result.reason }}
      </p>
      <p v-if="result.excluded_items > 0" class="muted" data-testid="excluded">
        {{ result.excluded_items }} 筆未納入
      </p>
      <div class="cost">
        <button type="button" class="link" data-testid="cost-toggle" @click="costOpen = !costOpen">
          本次費用
        </button>
        <span v-if="costOpen" data-testid="cost">{{ formatUsd(result.cost_usd) }}</span>
      </div>
    </section>
  </div>
</template>

<style scoped>
.ask {
  max-width: 48rem;
}
textarea {
  width: 100%;
  box-sizing: border-box;
}
.scope {
  display: flex;
  flex-wrap: wrap;
  gap: 0.75rem;
  margin: 0.5rem 0;
}
.muted {
  color: var(--muted);
}
.link {
  border: none;
  background: none;
  padding: 0;
  color: var(--ink);
  text-decoration: underline;
}
.cost {
  margin-top: 0.75rem;
  display: flex;
  gap: 0.5rem;
}
</style>

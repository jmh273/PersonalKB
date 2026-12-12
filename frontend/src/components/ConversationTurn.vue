<script setup lang="ts">
import { computed, ref } from 'vue'
import type { Source, Turn } from '../services/ask'
import { scopeLabel, shouldShowRewrite } from '../utils/conversation'
import { formatUsd } from '../utils/money'
import AnswerBody from './AnswerBody.vue'
import SourceList from './SourceList.vue'

// turn 為 null = 待回覆(只顯示問題與「查詢中…」)
const props = defineProps<{ question: string; turn: Turn | null; scopeNames?: string[] | null }>()

// 被擋下的回答仍花了錢:費用直接攤開
const costOpen = ref(props.turn?.status === 'blocked')

// 已刪除的項目:回答中的代號改成不可點的 <span>
const linkable = computed<Source[]>(() =>
  (props.turn?.sources ?? []).filter((s) => s.available !== false && s.item_id !== null) as Source[],
)
const scope = computed(() => scopeLabel(props.turn ? props.turn.category_names : (props.scopeNames ?? null)))
</script>

<template>
  <article class="turn" data-testid="turn">
    <p class="q" data-testid="turn-question">{{ turn ? turn.question : question }}</p>
    <p class="meta" data-testid="turn-scope">範圍:{{ scope }}</p>
    <template v-if="turn">
      <p v-if="turn.rewrite_fallback" class="meta" data-testid="turn-rewrite-failed">
        未能改寫,以原問題檢索
      </p>
      <p v-else-if="shouldShowRewrite(turn)" class="meta" data-testid="turn-rewrite">
        以「{{ turn.standalone_question }}」檢索
      </p>
      <template v-if="turn.status === 'answered' && turn.answer !== null">
        <AnswerBody :answer="turn.answer" :sources="linkable" />
        <SourceList :sources="turn.sources" />
      </template>
      <p v-else-if="turn.status === 'not_found'" data-testid="not-found">知識庫裡找不到相關內容</p>
      <p v-else-if="turn.status === 'blocked'" class="error" data-testid="blocked">
        {{ turn.reason }}
      </p>
      <p v-if="turn.excluded_items > 0" class="meta" data-testid="excluded">
        {{ turn.excluded_items }} 筆未納入
      </p>
      <div class="cost">
        <button type="button" class="link" data-testid="cost-toggle" @click="costOpen = !costOpen">
          本次費用
        </button>
        <span v-if="costOpen" data-testid="cost">{{ formatUsd(turn.cost_usd) }}</span>
      </div>
    </template>
    <p v-else class="meta" data-testid="turn-pending">查詢中…</p>
  </article>
</template>

<style scoped>
.turn {
  padding: 0.75rem 0;
  border-bottom: 1px solid #d5dce1;
}
.q {
  margin: 0;
  font-weight: 600;
  white-space: pre-wrap;
}
.meta {
  margin: 0.2rem 0;
  color: var(--muted);
  font-size: 0.85rem;
}
.link {
  border: none;
  background: none;
  padding: 0;
  color: var(--ink);
  text-decoration: underline;
}
.cost {
  margin-top: 0.5rem;
  display: flex;
  justify-content: flex-end;
  align-items: baseline;
  gap: 0.5rem;
}
</style>

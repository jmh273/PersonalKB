<script setup lang="ts">
import { computed } from 'vue'
import type { GraphRef } from '../services/graph'
import {
  groupRelationsByType,
  refLink,
  refText,
  sentenceParts,
  type GraphIndex,
} from '../utils/conceptGraph'

// 概念圖頁右欄:目前中心的卡片。
const props = defineProps<{ index: GraphIndex; centerId: string }>()
const emit = defineEmits<{ select: [id: string] }>()

const concept = computed(() => props.index.byId.get(props.centerId) ?? null)
const relations = computed(() => props.index.adj.get(props.centerId) ?? [])
const relationGroups = computed(() => groupRelationsByType(relations.value))
const groups = computed(() => props.index.groupsOf.get(props.centerId) ?? [])
const firstRef = computed(() => concept.value?.refs[0] ?? null)

function labelOf(id: string): string {
  return props.index.byId.get(id)?.label ?? id
}

interface RefView {
  text: string
  to: ReturnType<typeof refLink>
  stale: boolean
}

function view(ref: GraphRef): RefView {
  const source = props.index.sources.get(ref.source)
  return {
    text: refText(ref, source),
    to: refLink(ref, source),
    stale: source !== undefined && source.item_id !== null && source.stale,
  }
}
</script>

<template>
  <article v-if="concept" class="card" data-testid="concept-card">
    <h2 data-testid="card-title">{{ concept.label }}</h2>
    <p class="meta" data-testid="card-meta">
      <span v-if="concept.topic">{{ concept.topic }}</span>
      <span v-if="concept.topic && firstRef"> ・ </span>
      <template v-if="firstRef">
        <span>首次出處:</span>
        <template v-for="v in [view(firstRef)]" :key="v.text">
          <RouterLink v-if="v.to" :to="v.to" data-testid="card-ref">{{ v.text }}</RouterLink>
          <span v-else data-testid="card-ref-plain">{{ v.text }}</span>
          <span v-if="v.stale" class="stale" data-testid="card-stale">原文已更新,位置可能有偏差</span>
        </template>
      </template>
    </p>
    <p class="note" data-testid="card-note">{{ concept.note || '(沒有說明)' }}</p>

    <section v-for="group in relationGroups" :key="group.type" :data-testid="`card-group-${group.type}`">
      <h3>{{ group.label }}({{ group.relations.length }})</h3>
      <div v-for="(r, i) in group.relations" :key="i" class="rel" data-testid="card-rel">
        <template v-if="r.from === centerId">
          {{ labelOf(r.from) }} {{ sentenceParts(r.type).pre }}
          <button type="button" class="link" data-testid="card-link" @click="emit('select', r.to)">
            {{ labelOf(r.to) }}
          </button>
          <template v-if="sentenceParts(r.type).post">{{ ` ${sentenceParts(r.type).post}` }}</template>
        </template>
        <template v-else>
          <button type="button" class="link" data-testid="card-link" @click="emit('select', r.from)">
            {{ labelOf(r.from) }}
          </button>
          {{ sentenceParts(r.type).pre }} {{ labelOf(r.to) }}
          <template v-if="sentenceParts(r.type).post">{{ ` ${sentenceParts(r.type).post}` }}</template>
        </template>
        <span v-if="r.confidence === 'ambiguous'" class="tag" data-testid="tag-ambiguous">存疑</span>
        <span v-else-if="r.confidence === 'inferred'" class="tag" data-testid="tag-inferred">推論</span>
        <span v-for="(ref, j) in r.refs" :key="j" class="src">
          <template v-for="v in [view(ref)]" :key="v.text">
            <RouterLink v-if="v.to" :to="v.to" data-testid="ref-link">{{ v.text }}</RouterLink>
            <span v-else data-testid="ref-plain">{{ v.text }}</span>
            <span v-if="v.stale" class="stale" data-testid="ref-stale">原文已更新,位置可能有偏差</span>
          </template>
        </span>
      </div>
    </section>

    <section v-if="groups.length > 0" data-testid="card-groups">
      <h3>所屬群組</h3>
      <div v-for="g in groups" :key="g.id" class="rel" data-testid="card-group">
        <b>{{ g.label }}</b>:
        <template v-for="(id, i) in g.concepts" :key="id">
          <template v-if="i > 0">、</template>
          <button type="button" class="link" data-testid="group-member" @click="emit('select', id)">
            {{ labelOf(id) }}
          </button>
        </template>
      </div>
    </section>
  </article>
</template>

<style scoped>
.card h2 {
  margin: 0 0 0.25rem;
  font-size: 20px;
}
.meta {
  margin: 0 0 0.5rem;
  font-size: 13px;
  color: var(--muted);
}
.meta a {
  color: var(--ink);
}
.note {
  margin: 0 0 0.75rem;
  line-height: 1.6;
}
h3 {
  margin: 0.9rem 0 0.25rem;
  font-size: 14px;
  font-weight: 600;
  color: var(--muted);
}
.rel {
  margin: 0.25rem 0;
  font-size: 14px;
  line-height: 1.6;
  overflow-wrap: anywhere;
}
.link {
  padding: 0;
  border: 0;
  background: transparent;
  font: inherit;
  color: var(--ink);
  text-decoration: underline;
}
.tag {
  margin-left: 0.35rem;
  padding: 0 0.3rem;
  border: 1px solid var(--muted);
  font-size: 12px;
  color: var(--muted);
}
.src {
  display: inline-block;
  margin-left: 0.35rem;
  font-size: 12px;
  color: var(--muted);
}
.src a {
  color: var(--ink);
}
.stale {
  margin-left: 0.25rem;
  font-size: 12px;
  color: var(--muted);
}
</style>

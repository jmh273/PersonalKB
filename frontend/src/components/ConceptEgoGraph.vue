<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import {
  centerBoxWidth,
  egoLayout,
  egoNeighbors,
  relationColor,
  relationLabel,
  type GraphIndex,
} from '../utils/conceptGraph'

// 概念圖頁中央:選定概念與直接相鄰概念的放射狀圖。SVG 由模板產生,標籤文字由 Vue 跳脫。
const props = defineProps<{ index: GraphIndex; centerId: string }>()
const emit = defineEmits<{ select: [id: string] }>()

const DEFAULT_W = 800
const DEFAULT_H = 560
const canvas = ref<HTMLElement | null>(null)
const width = ref(DEFAULT_W)
const height = ref(DEFAULT_H)
let observer: ResizeObserver | null = null

onMounted(() => {
  // jsdom 沒有 ResizeObserver:保留預設尺寸
  if (typeof ResizeObserver === 'undefined' || !canvas.value) return
  observer = new ResizeObserver((entries) => {
    const rect = entries[0]?.contentRect
    if (rect && rect.width > 0 && rect.height > 0) {
      width.value = rect.width
      height.value = rect.height
    }
  })
  observer.observe(canvas.value)
})
onBeforeUnmount(() => observer?.disconnect())

const neighbors = computed(() => egoNeighbors(props.index, props.centerId))
const centerLabel = computed(() => props.index.byId.get(props.centerId)?.label ?? '')
const layout = computed(() => egoLayout(neighbors.value, width.value, height.value, labelOf, centerLabel.value))
const centerWidth = computed(() => centerBoxWidth(centerLabel.value))
const legend = computed(() => {
  const types: string[] = []
  for (const n of neighbors.value) if (!types.includes(n.relation.type)) types.push(n.relation.type)
  return types.map((type) => ({ type, label: relationLabel(type), color: relationColor(type) }))
})

function labelOf(id: string): string {
  return props.index.byId.get(id)?.label ?? id
}

function dash(confidence: string): string | undefined {
  return confidence === 'inferred' ? '6 4' : confidence === 'ambiguous' ? '2 4' : undefined
}
</script>

<template>
  <div class="ego">
    <p class="hint" data-testid="ego-hint">
      <span data-testid="ego-count">{{ neighbors.length }} 個相關概念</span>
      <span v-for="item in legend" :key="item.type" class="legend-item" data-testid="ego-legend">
        <span class="swatch" :style="{ color: item.color }" aria-hidden="true">■</span>{{ item.label }}
      </span>
    </p>
    <div ref="canvas" class="canvas">
      <svg
        :viewBox="`0 0 ${width} ${height}`"
        role="group"
        :aria-label="`${centerLabel} 的相鄰概念`"
        data-testid="ego-svg"
      >
        <template v-for="p in layout.points" :key="`edge-${p.other}`">
          <line
            data-testid="ego-edge"
            :data-type="p.relation.type"
            :data-confidence="p.relation.confidence"
            :x1="layout.cx"
            :y1="layout.cy"
            :x2="p.x"
            :y2="p.y"
            :stroke="relationColor(p.relation.type)"
            :stroke-dasharray="dash(p.relation.confidence)"
            stroke-width="1.8"
          />
          <text
            v-if="p.showEdgeText"
            data-testid="ego-edge-text"
            class="edge-text"
            :x="p.edgeX"
            :y="p.edgeY"
            text-anchor="middle"
          >
            {{ relationLabel(p.relation.type) }}
          </text>
        </template>
        <g
          v-for="p in layout.points"
          :key="`node-${p.other}`"
          class="node"
          role="button"
          tabindex="0"
          data-testid="ego-node"
          :data-id="p.other"
          :aria-label="`${relationLabel(p.relation.type)}:${labelOf(p.other)}`"
          @click="emit('select', p.other)"
          @keydown.enter.prevent="emit('select', p.other)"
          @keydown.space.prevent="emit('select', p.other)"
        >
          <title>{{ relationLabel(p.relation.type) }}:{{ p.full }}</title>
          <circle :cx="p.x" :cy="p.y" r="7" :stroke="relationColor(p.relation.type)" />
          <text :x="p.tx" :y="p.ty" :text-anchor="p.anchor">{{ p.text }}</text>
        </g>
        <g class="center" data-testid="ego-center">
          <rect
            :x="layout.cx - centerWidth / 2"
            :y="layout.cy - 19"
            :width="centerWidth"
            height="38"
            rx="8"
          />
          <text :x="layout.cx" :y="layout.cy + 6" text-anchor="middle">{{ centerLabel }}</text>
        </g>
      </svg>
    </div>
  </div>
</template>

<style scoped>
.ego {
  display: flex;
  flex-direction: column;
  height: 100%;
  min-height: 0;
}
.hint {
  margin: 0 0 0.25rem;
  font-size: 13px;
  color: var(--muted);
}
.legend-item {
  margin-left: 0.6rem;
  white-space: nowrap;
}
.swatch {
  margin-right: 0.15rem;
}
.canvas {
  position: relative;
  flex: 1 1 0;
  min-height: 0;
}
svg {
  position: absolute;
  inset: 0;
  width: 100%;
  height: 100%;
}
.edge-text {
  font-size: 12px;
  fill: var(--muted);
}
.node {
  cursor: pointer;
}
.node circle {
  fill: #fff;
  stroke-width: 2;
}
.node text {
  font-size: 14px;
  fill: var(--ink);
}
.node:hover text,
.node:focus-visible text {
  text-decoration: underline;
}
.node:focus-visible {
  outline: 2px solid var(--ink);
  outline-offset: 2px;
}
.center rect {
  fill: var(--ink);
}
.center text {
  font-size: 16px;
  font-weight: 600;
  fill: #fff;
}
</style>

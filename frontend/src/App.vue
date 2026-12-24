<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useRoute } from 'vue-router'
import { fetchVersion } from './services/api'
import type { Section } from './router'
import { formatVersion } from './utils/version'

const title = '個人知識庫'

// 目前所屬的導覽區段來自路由的 meta 宣告,不靠網址字串推測
const route = useRoute()
const current = computed<Section | null>(() => route.meta.section ?? null)

// 版號讀取中或取不到時不顯示、不報錯、不重試
const version = ref<string | null>(null)
onMounted(async () => {
  try {
    version.value = formatVersion((await fetchVersion()).version)
  } catch {
    version.value = null
  }
})

function ariaCurrent(section: Section): 'true' | undefined {
  return current.value === section ? 'true' : undefined
}
</script>

<template>
  <div
    class="app-shell"
    data-testid="app-shell"
    :class="{ 'app-shell--fill': route.meta.layout === 'fill' }"
  >
    <header class="app-header">
      <div class="app-brand">
        <RouterLink to="/" class="app-title">{{ title }}</RouterLink>
        <span v-if="version" class="app-version" data-testid="app-version">{{ version }}</span>
      </div>
      <nav class="app-nav">
        <RouterLink
          to="/"
          data-testid="nav-library"
          :class="{ 'is-current': current === 'library' }"
          :aria-current="ariaCurrent('library')"
          >資料</RouterLink
        >
        <RouterLink
          to="/ask"
          data-testid="nav-ask"
          :class="{ 'is-current': current === 'ask' }"
          :aria-current="ariaCurrent('ask')"
          >問答</RouterLink
        >
        <RouterLink
          to="/graphs"
          data-testid="nav-graph"
          :class="{ 'is-current': current === 'graph' }"
          :aria-current="ariaCurrent('graph')"
          >概念圖</RouterLink
        >
        <RouterLink
          to="/settings"
          data-testid="nav-settings"
          :class="{ 'is-current': current === 'settings' }"
          :aria-current="ariaCurrent('settings')"
          >設定</RouterLink
        >
      </nav>
    </header>
    <main class="app-main">
      <RouterView />
    </main>
  </div>
</template>

<style>
:root {
  --ink: #1e2a32;
  --paper: #ffffff;
  --bar: #f3f5f7;
  --accent: #2f5d7c;
  --muted: #66737d;
  --line: #d5dce1;
  --font: 'Microsoft JhengHei UI', 'Microsoft JhengHei', system-ui, sans-serif;
  --page-pad-x: 1.5rem;
  --content-max: 72rem;
}
html {
  scroll-padding-top: 4rem;
}
body {
  margin: 0;
  font-family: var(--font);
  color: var(--ink);
  background: var(--paper);
}
.app-header {
  position: sticky;
  top: 0;
  z-index: 20;
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  column-gap: 4.5rem;
  row-gap: 0.25rem;
  padding: 0 var(--page-pad-x);
  background: var(--bar);
  border-bottom: 1px solid var(--line);
}
.app-brand {
  display: flex;
  align-items: baseline;
  gap: 0.5rem;
}
.app-version {
  font-size: 12px;
  font-weight: 400;
  color: var(--ink);
}
.app-title {
  font-size: 18px;
  font-weight: 700;
  color: var(--ink);
  text-decoration: none;
}
.app-nav {
  display: flex;
  gap: 1.75rem;
  font-size: 15px;
}
.app-nav a {
  padding: 0.75rem 0;
  border-bottom: 3px solid transparent;
  color: var(--ink);
  font-weight: 400;
  text-decoration: none;
}
.app-nav a.is-current {
  border-bottom-color: var(--accent);
  font-weight: 600;
}
.app-main {
  box-sizing: content-box;
  max-width: var(--content-max);
  padding: 1.25rem var(--page-pad-x) 2rem;
}
.app-shell--fill {
  display: flex;
  flex-direction: column;
  height: 100vh;
  height: 100dvh;
  min-height: 30rem;
}
.app-shell--fill > .app-header {
  flex: none;
}
.app-shell--fill > .app-main {
  flex: 1 1 0;
  min-height: 0;
  display: flex;
  flex-direction: column;
}
@media (max-width: 640px) {
  .app-shell--fill {
    display: block;
    height: auto;
    min-height: 0;
  }
  .app-shell--fill > .app-main {
    display: block;
  }
}
h1 {
  margin: 0 0 0.25rem;
  font-size: 22px;
  font-weight: 600;
  color: var(--ink);
}
.page-desc {
  margin: 0 0 1.25rem;
  color: var(--muted);
}
button,
a.button {
  padding: 0.3rem 0.8rem;
  border: 1px solid var(--muted);
  border-radius: 2px;
  background: var(--paper);
  color: var(--ink);
  font: inherit;
  text-decoration: none;
}
button {
  cursor: pointer;
}
button:disabled {
  opacity: 0.5;
  cursor: not-allowed;
}
button.primary {
  border-color: var(--accent);
  background: var(--accent);
  color: #fff;
}
button.primary:disabled {
  opacity: 0.5;
  cursor: not-allowed;
}
input:not([type='checkbox']):not([type='radio']),
select,
textarea {
  padding: 0.3rem 0.5rem;
  border: 1px solid var(--muted);
  border-radius: 2px;
  font: inherit;
}
input[type='radio'],
input[type='checkbox'] {
  accent-color: var(--accent);
}
:focus-visible {
  outline: 2px solid var(--ink);
  outline-offset: 2px;
}
.error {
  color: #b42318;
}
</style>

<script setup lang="ts">
const title = '個人知識庫'
</script>

<template>
  <header class="app-header">
    <RouterLink to="/" class="app-title">{{ title }}</RouterLink>
  </header>
  <main class="app-main">
    <RouterView />
  </main>
</template>

<style>
body {
  margin: 0;
  font-family: system-ui, 'Microsoft JhengHei', sans-serif;
  color: #1f2328;
}
.app-header {
  padding: 0.6rem 1rem;
  border-bottom: 1px solid #d8dee4;
}
.app-title {
  font-weight: 600;
  color: inherit;
  text-decoration: none;
}
.app-main {
  padding: 1rem;
}
button {
  cursor: pointer;
}
.error {
  color: #b42318;
}
</style>

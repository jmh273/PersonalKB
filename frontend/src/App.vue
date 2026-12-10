<script setup lang="ts">
const title = '個人知識庫'
</script>

<template>
  <header class="app-header">
    <RouterLink to="/" class="app-title">{{ title }}</RouterLink>
    <nav class="app-nav">
      <RouterLink to="/" data-testid="nav-library">資料</RouterLink>
      <RouterLink to="/ask" data-testid="nav-ask">問答</RouterLink>
      <RouterLink to="/settings" data-testid="nav-settings">設定</RouterLink>
    </nav>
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
  display: flex;
  gap: 1.5rem;
  align-items: baseline;
  padding: 0.6rem 1rem;
  border-bottom: 1px solid #d8dee4;
}
.app-title {
  font-weight: 600;
  color: inherit;
  text-decoration: none;
}
.app-nav {
  display: flex;
  gap: 1rem;
}
.app-nav a {
  color: inherit;
  text-decoration: none;
}
.app-nav a.router-link-exact-active {
  font-weight: 600;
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

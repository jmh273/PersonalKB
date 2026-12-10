<script setup lang="ts">
import type { SourceLink } from '../utils/citations'

// 站內路徑用 RouterLink;PDF 原檔是 API 網址,在新分頁交給瀏覽器內建檢視器。
defineProps<{ link: SourceLink }>()
</script>

<template>
  <RouterLink v-if="link.type === 'route'" :to="link.to"><slot /></RouterLink>
  <a v-else :href="link.href" target="_blank" rel="noopener"><slot /></a>
</template>

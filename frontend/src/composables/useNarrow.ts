// 760px 以下是上圖下文:DOM 順序要跟著換,Tab 順序才和看到的一致。斷點與 CSS 的 @media 相同。
import { onBeforeUnmount, ref } from 'vue'

export const NARROW_QUERY = '(max-width: 760px)'

export function useNarrow() {
  const query = typeof window.matchMedia === 'function' ? window.matchMedia(NARROW_QUERY) : null
  const narrow = ref(query?.matches ?? false)
  const update = () => (narrow.value = query?.matches ?? false)
  query?.addEventListener('change', update)
  onBeforeUnmount(() => query?.removeEventListener('change', update))
  return narrow
}

import { createRouter, createWebHistory } from 'vue-router'
import LibraryView from './views/LibraryView.vue'
import ImportView from './views/ImportView.vue'
import PlayerView from './views/PlayerView.vue'

export const routes = [
  { path: '/', name: 'library', component: LibraryView },
  { path: '/import', name: 'import', component: ImportView },
  { path: '/items/:id/play', name: 'player', component: PlayerView },
]

export function createAppRouter(history = createWebHistory()) {
  return createRouter({ history, routes })
}

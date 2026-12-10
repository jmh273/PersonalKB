import { createRouter, createWebHistory } from 'vue-router'
import LibraryView from './views/LibraryView.vue'
import ImportView from './views/ImportView.vue'
import DocumentImportView from './views/DocumentImportView.vue'
import DocumentView from './views/DocumentView.vue'
import PlayerView from './views/PlayerView.vue'
import AskView from './views/AskView.vue'
import SettingsView from './views/SettingsView.vue'

export const routes = [
  { path: '/', name: 'library', component: LibraryView },
  { path: '/import', name: 'import', component: ImportView },
  { path: '/import/documents', name: 'import-documents', component: DocumentImportView },
  { path: '/items/:id/play', name: 'player', component: PlayerView },
  { path: '/items/:id/view', name: 'document', component: DocumentView },
  { path: '/ask', name: 'ask', component: AskView },
  { path: '/settings', name: 'settings', component: SettingsView },
]

export function createAppRouter(history = createWebHistory()) {
  return createRouter({ history, routes })
}

import { createRouter, createWebHistory, type RouteRecordRaw } from 'vue-router'
import LibraryView from './views/LibraryView.vue'
import ImportView from './views/ImportView.vue'
import DocumentImportView from './views/DocumentImportView.vue'
import DocumentView from './views/DocumentView.vue'
import PlayerView from './views/PlayerView.vue'
import AskView from './views/AskView.vue'
import SettingsView from './views/SettingsView.vue'
import ConceptGraphView from './views/ConceptGraphView.vue'
import GraphsView from './views/GraphsView.vue'
import GraphImportView from './views/GraphImportView.vue'

// 每條路由所屬的導覽區段;頂列依它標示「目前位置」,不靠網址字串推測。
export type Section = 'library' | 'ask' | 'graph' | 'settings'

declare module 'vue-router' {
  interface RouteMeta {
    section?: Section
    // 'fill':頁面佔滿頂列以下的視窗高度、頁面本身不捲動(內部各區自行捲動)
    layout?: 'fill'
  }
}

export const routes: RouteRecordRaw[] = [
  { path: '/', name: 'library', component: LibraryView, meta: { section: 'library' } },
  { path: '/import', name: 'import', component: ImportView, meta: { section: 'library' } },
  { path: '/import/documents', name: 'import-documents', component: DocumentImportView, meta: { section: 'library' } },
  { path: '/items/:id/play', name: 'player', component: PlayerView, meta: { section: 'library' } },
  { path: '/items/:id/view', name: 'document', component: DocumentView, meta: { section: 'library' } },
  { path: '/import/graph', name: 'import-graph', component: GraphImportView, meta: { section: 'library' } },
  { path: '/graphs', name: 'graphs', component: GraphsView, meta: { section: 'graph' } },
  { path: '/graphs/:id', name: 'concept-graph', component: ConceptGraphView, meta: { section: 'graph' } },
  // 舊網址轉址(保留查詢參數,既有連結不斷)
  {
    path: '/categories/:id/graph',
    redirect: (to) => ({ path: `/graphs/${String(to.params.id)}`, query: to.query }),
    meta: { section: 'graph' },
  },
  { path: '/ask', name: 'ask', component: AskView, meta: { section: 'ask', layout: 'fill' } },
  { path: '/settings', name: 'settings', component: SettingsView, meta: { section: 'settings' } },
]

export function createAppRouter(history = createWebHistory()) {
  return createRouter({ history, routes })
}

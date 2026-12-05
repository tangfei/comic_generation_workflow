import { ref, watch } from 'vue'
export const notice = ref('')
let toastTimer: ReturnType<typeof setTimeout> | undefined
watch(notice, (value) => {
  clearTimeout(toastTimer)
  if (value)
    toastTimer = setTimeout(() => {
      notice.value = ''
    }, 5000)
})
let activeProjectId = new URLSearchParams(location.hash.split('?')[1] || '').get('project') || ''
export async function api<T = any>(path: string, body?: unknown): Promise<T> {
  const response = await fetch(path, {
    credentials: 'same-origin',
    method: body === undefined ? 'GET' : 'POST',
    headers: {
      ...(body instanceof FormData ? {} : { 'Content-Type': 'application/json' }),
      ...(activeProjectId ? { 'X-Project-Id': activeProjectId } : {}),
    },
    body: body === undefined ? undefined : body instanceof FormData ? body : JSON.stringify(body),
  })
  const data = await response.json()
  if (!response.ok) {
    if (response.status === 401) window.dispatchEvent(new Event('session-expired'))
    throw new Error(typeof data.detail === 'string' ? data.detail : '请求失败，请检查输入')
  }
  if (
    ['/api/project/load', '/api/project/new', '/api/book/open', '/api/book/chapter/open'].includes(
      path
    )
  ) {
    activeProjectId = data.project_id || data.project?.id || data.id || activeProjectId
  } else if (path === '/api/project' && !activeProjectId) activeProjectId = data.id || ''
  if (path === '/api/project/delete' && (body as any)?.id === activeProjectId)
    activeProjectId = data.project_id || ''
  return data
}
// Opening an existing workspace changes navigation context, not saved content.
const navigationActions = new Set(['/api/project/load', '/api/book/open', '/api/book/chapter/open'])
export async function action(path: string, body: unknown = {}) {
  try {
    const data = await api(path, body)
    if (!navigationActions.has(path)) {
      notice.value = data.job_id
        ? ['/api/character/state', '/api/book/chapter/shot/save'].includes(path)
          ? '保存已排队，将在前序任务完成后写入'
          : '已加入任务队列，可在任务中心查看进度'
        : data.deleted_at || /删除/.test(data.message || '')
          ? '已删除'
          : data.message || '已保存'
    }
    return data
  } catch (error) {
    notice.value = String(error)
    return null
  }
}
export const imageUrl = (path: string, version?: string) =>
  '/api/image?path=' +
  encodeURIComponent(path) +
  (version ? '&v=' + encodeURIComponent(version) : '')
export interface Character {
  first_appearance?: string
  created_at?: string
  id: string
  name: string
  gender: string
  age: string
  identity: string
  design: string
  pose_status?: string
  top_status?: string
  design_status?: string
  asset_version: string
  hard_features: Record<string, string>
  feature_overrides: Record<string, string>
  creative_brief: string
  image_status: string
  main_visual: string
  face_ref: string
  pose_sheet: string
  top_view: string
  face_source: string
  views: Record<string, string>
  extra_looks: Record<string, Record<string, string>>
}
export interface Project {
  project_kind: 'single' | 'book' | 'chapter'
  book_id: string
  chapter_id: string
  chapters: unknown[]
  id: string
  title: string
  novel_text: string
  summary: string
  style: string
  characters: Character[]
  shots: any[]
  pages: any[]
}
export interface AssetState {
  pose_gallery_id?: string
  pose_gallery_hint?: string
  id: string
  name: string
  description: string
  chapter: string
  evidence: string
  source: string
  image?: string
  scene_details?: Record<string, string>
  scene_details_source?: string
  scene_plan?: { inferred_fields?: string[] }
  versions?: {
    path: string
    revision: string
    description: string
    style: string
    sampling?: { model: string; steps: number; cfg?: number }
    reference?: { path: string; source: string; project_id: string; character_id: string }
  }[]
  stale?: boolean
  needs_review?: boolean
  needs_regeneration?: boolean
  edited_at?: number
}
export interface Library {
  characters: Record<string, { states: AssetState[] }>
  chunks: any[]
  coverage: number
  conflicts: string[]
}

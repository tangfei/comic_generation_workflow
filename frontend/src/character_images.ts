import type { Character } from './api'

// Historical English keys and generated Chinese keys share one semantic view.
export function characterImages(c: Character & { triple_view?: string }): [string, string][] {
  const aliases: Record<string, string> = {
    front: '主视图',
    正面: '主视图',
    主视觉图: '主视图',
    side: '侧面',
    back: '背面',
    top: '俯视图',
    side_l: '左侧面',
    side_r: '右侧面',
    left: '左侧面',
    right: '右侧面',
  }
  const result = new Map<string, string>()
  for (const [label, path] of Object.entries({
    主视图: c.main_visual,
    面部特写: c.face_ref,
    姿态总图: c.pose_sheet,
    三视图: c.triple_view,
    俯视图: c.top_view,
  })) {
    if (path) result.set(label, path)
  }
  // Prefer current canonical Chinese entries over legacy aliases, irrespective of order.
  const entries = Object.entries(c.views || {}).sort(
    ([a], [b]) => Number(a in aliases) - Number(b in aliases)
  )
  for (const [key, path] of entries) {
    const label = aliases[key] || key
    if (path && !result.has(label)) result.set(label, path)
  }
  const seen = new Set<string>()
  return [...result].filter(([, path]) => {
    if (seen.has(path)) return false
    seen.add(path)
    return true
  })
}

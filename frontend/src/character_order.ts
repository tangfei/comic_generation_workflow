export function orderCharacters<T extends { created_at?: string; first_appearance?: string }>(
  rows: T[]
): T[] {
  const offset = (value?: string) =>
    value && /^\d+$/.test(value.trim()) ? Number(value) : Number.POSITIVE_INFINITY
  return rows
    .map((row, index) => ({ row, index }))
    .sort((a, b) => {
      const left = offset(a.row.first_appearance),
        right = offset(b.row.first_appearance)
      if (left !== right) return left - right
      return (a.row.created_at || '').localeCompare(b.row.created_at || '') || a.index - b.index
    })
    .map(({ row }) => row)
}

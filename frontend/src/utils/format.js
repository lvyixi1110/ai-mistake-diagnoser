/**
 * 只放与「展示」有关的小工具，不放业务判断。
 */

/** ISO（带时区偏移）→ `2026-12-04 17:20`；解析失败时原样返回，不让页面炸掉。 */
export function formatTime(iso) {
  if (!iso) return '—'
  const d = new Date(iso)
  if (Number.isNaN(d.getTime())) return iso
  const p = (n) => String(n).padStart(2, '0')
  return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())} ${p(d.getHours())}:${p(d.getMinutes())}`
}

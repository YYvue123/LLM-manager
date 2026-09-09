/** GPU 显存占用率：纠正把 MB 多乘 10 或把已是百分比再乘 100 的情况 */
export function gpuMemoryPercent(gpu) {
  const total = Number(gpu?.memory_total_mb)
  let used = Number(gpu?.memory_used_mb)
  if (!Number.isFinite(total) || total <= 0 || !Number.isFinite(used) || used < 0) return 0
  let p = (used / total) * 100
  while (p > 100.5 && used >= 10) {
    used /= 10
    p = (used / total) * 100
  }
  return Math.max(0, Math.min(100, Math.round(p)))
}

export function formatSizeGb(value) {
  const n = Number(value)
  if (!Number.isFinite(n)) return '-'
  return `${n.toFixed(2)} GB`
}

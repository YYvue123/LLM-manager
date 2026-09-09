/** GPU 显存占用率：used_mib / total_mib × 100，与工作台 / 系统监控 / 节点设备状态共用。 */
export function gpuMemoryPercent(gpu) {
  const reported = Number(gpu?.memory_percent)
  if (Number.isFinite(reported) && reported >= 0) {
    return Math.max(0, Math.min(100, Math.round(reported)))
  }
  const total = Number(gpu?.memory_total_mb)
  const used = Number(gpu?.memory_used_mb)
  if (!Number.isFinite(total) || total <= 0 || !Number.isFinite(used) || used < 0) return 0
  return Math.max(0, Math.min(100, Math.round((used / total) * 100)))
}

export function formatGpuMemory(gpu) {
  const total = Number(gpu?.memory_total_mb)
  const used = Number(gpu?.memory_used_mb)
  if (!Number.isFinite(total) || total <= 0) return ''
  const usedGb = (Number.isFinite(used) && used > 0 ? used : 0) / 1024
  return `${usedGb.toFixed(2)} / ${(total / 1024).toFixed(2)} GB`
}

export function formatSizeGb(value) {
  const n = Number(value)
  if (!Number.isFinite(n)) return '-'
  return `${n.toFixed(2)} GB`
}

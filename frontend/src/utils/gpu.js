/** 整卡显存占用率：nvidia-smi used / total × 100。不含推理引擎预留与模型权重的换算。 */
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

export function modelWeightLabel(gpu) {
  const size = Number(gpu?.model_size_gb ?? gpu?.size_gb)
  const total = Number(gpu?.memory_total_mb)
  if (!Number.isFinite(size) || size <= 0) return ''
  if (!Number.isFinite(total) || total <= 0) return `模型权重 ${size.toFixed(2)} GB`
  const pct = Math.max(0, Math.min(100, Math.round((size * 1024 / total) * 100)))
  return `模型权重 ${size.toFixed(2)} GB（约 ${pct}%）`
}

export function reservedMemoryHint(gpu) {
  const u = Number(gpu?.gpu_memory_utilization)
  if (!Number.isFinite(u) || u <= 0) return ''
  return `推理服务预留约 ${Math.round(u * 100)}% 整卡，不是小参数量把显存用满`
}

export function formatGpuProcess(proc) {
  const name = String(proc?.name || '进程').split(/[\\/]/).pop()
  const mb = Number(proc?.memory_used_mb)
  if (!Number.isFinite(mb)) return name
  return `${name} ${(mb / 1024).toFixed(2)} GB`
}

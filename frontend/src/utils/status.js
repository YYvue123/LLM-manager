/** 任务 / 评估 / 导出状态：中文文案与 Tag 类型 */

export const TASK_STATUS_LABELS = {
  pending: '待执行',
  preparing: '准备中',
  running: '运行中',
  finalizing: '保存与校验中',
  stopping: '停止中',
  cancelled: '已取消',
  completed: '已完成',
  failed: '失败'
}

export const EXPORT_STATUS_LABELS = {
  pending: '等待导出',
  converting: '转换中',
  verifying: '校验中',
  completed: '已导出',
  failed: '导出失败',
  cancelled: '已取消'
}

export const EVAL_STATUS_LABELS = {
  pending: '待执行',
  running: '运行中',
  completed: '已完成',
  failed: '失败',
  cancelled: '已取消'
}

const TASK_STATUS_TYPES = {
  pending: 'info',
  preparing: 'warning',
  running: 'warning',
  finalizing: 'warning',
  stopping: 'warning',
  cancelled: 'info',
  completed: 'success',
  failed: 'danger'
}

export function statusTagType(status) {
  return TASK_STATUS_TYPES[status] || 'info'
}

export function taskStatusLabel(status) {
  if (!status) return '-'
  return TASK_STATUS_LABELS[status] || status
}

export function exportStatusLabel(status) {
  if (!status) return '未导出'
  return EXPORT_STATUS_LABELS[status] || status
}

export function evalStatusLabel(status) {
  if (!status) return '-'
  return EVAL_STATUS_LABELS[status] || TASK_STATUS_LABELS[status] || status
}

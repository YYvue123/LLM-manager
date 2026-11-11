/**
 * API 统一封装
 */
import request from '@/utils/request'

// 认证
export const authApi = {
  login: (data) => request.post('/auth/login', data),
  register: (data) => request.post('/auth/register', data)
}

// 仪表盘
export const dashboardApi = {
  getStats: () => request.get('/dashboard/stats'),
  getTaskTrend: () => request.get('/dashboard/task-trend'),
  getGpuUsage: () => request.get('/dashboard/gpu-usage'),
  getWorkbench: () => request.get('/dashboard/workbench')
}

// 数据集
export const datasetsApi = {
  list: (params) => request.get('/datasets', { params }),
  get: (id) => request.get(`/datasets/${id}`),
  preview: (id, limit = 5) => request.get(`/datasets/${id}/preview`, { params: { limit } }),
  download: (id) => request.get(`/datasets/${id}/download`, { responseType: 'blob' }),
  /** 媒体文件（相对 UPLOAD_DIR 的 rel 路径，如 seed_datasets/mm50_eval/assets/in_0.png） */
  mediaUrl: (datasetId, relPath) => {
    const rel = String(relPath || '').replace(/^\/+/, '')
    return `/api/datasets/${datasetId}/media/${encodeURI(rel).replace(/#/g, '%23')}`
  },
  upload: (file, name, description, onUploadProgress, extra = {}) => {
    const form = new FormData()
    form.append('file', file)
    form.append('name', name || '')
    form.append('description', description || '')
    if (extra.parent_id) form.append('parent_id', String(extra.parent_id))
    if (extra.version) form.append('version', extra.version)
    if (extra.quality_status) form.append('quality_status', extra.quality_status)
    if (extra.quality_notes) form.append('quality_notes', extra.quality_notes)
    return request.post('/datasets/upload', form, {
      timeout: 300000,
      onUploadProgress: onUploadProgress || undefined
    })
  },
  delete: (id) => request.delete(`/datasets/${id}`),
  batchDelete: (ids) => request.post('/datasets/batch-delete', { ids })
}

// 基础模型
export const baseModelsApi = {
  list: (params) => request.get('/base_models', { params }),
  listAll: () => request.get('/base_models/options'),
    listScanCandidates: () => request.get('/base_models/scan-candidates', { timeout: 120000 }),
  get: (id) => request.get(`/base_models/${id}`),
  create: (data) => request.post('/base_models', data),
  update: (id, data) => request.put(`/base_models/${id}`, data),
  delete: (id) => request.delete(`/base_models/${id}`)
}

// 任务
export const tasksApi = {
  list: (params) => request.get('/tasks', { params }),
  get: (id) => request.get(`/tasks/${id}`),
  getTrainingParamsSpec: () => request.get('/tasks/training-params-spec'),
  estimate: (params) => request.get('/tasks/estimate', { params }),
  create: (data) => request.post('/tasks', data),
  stop: (id) => request.post(`/tasks/${id}/stop`),
  resume: (id, step) => request.post(`/tasks/${id}/resume/${step}`),
  retry: (id) => request.post(`/tasks/${id}/retry`),
  exportModel: (id) => request.post(`/tasks/${id}/export`),
  stopExport: (id, exportId) => request.post(`/tasks/${id}/exports/${exportId}/stop`),
  exportLogs: (id, exportId, offset = 0) => request.get(`/tasks/${id}/exports/${exportId}/logs`, { params: { offset } }),
  delete: (id) => request.delete(`/tasks/${id}`),
  createCheckpointDownloadTicket: (taskId, step) =>
    request.post(`/tasks/${taskId}/checkpoint/${step}/download-ticket`),
  downloadCheckpoint: (taskId, step) =>
    request.get(`/tasks/${taskId}/checkpoint/${step}/download`, {
      responseType: 'blob',
      timeout: 3600000
    }),
  getCheckpoints: (taskId) => request.get(`/tasks/${taskId}/checkpoints`)
}

// 实验分组
export const experimentsApi = {
  list: (params) => request.get('/experiments', { params }),
  listOptions: () => request.get('/experiments/options'),
  get: (id) => request.get(`/experiments/${id}`),
  getTasks: (id) => request.get(`/experiments/${id}/tasks`),
  create: (data) => request.post('/experiments', data),
  update: (id, data) => request.put(`/experiments/${id}`, data),
  delete: (id) => request.delete(`/experiments/${id}`)
}

// 任务模板
export const taskTemplatesApi = {
  list: (params) => request.get('/task-templates', { params }),
  listOptions: () => request.get('/task-templates/options'),
  get: (id) => request.get(`/task-templates/${id}`),
  create: (data) => request.post('/task-templates', data),
  update: (id, data) => request.put(`/task-templates/${id}`, data),
  delete: (id) => request.delete(`/task-templates/${id}`)
}

// 角色与权限
export const rolesApi = {
  list: () => request.get('/roles'),
  listPermissions: () => request.get('/roles/permissions'),
  get: (id) => request.get(`/roles/${id}`),
  update: (id, data) => request.put(`/roles/${id}`, data)
}

// 用户管理
export const usersApi = {
  list: (params) => request.get('/users', { params }),
  listOptions: () => request.get('/users/options'),
  getMe: () => request.get('/users/me'),
  getMeAvatar: () => request.get('/users/me/avatar', { responseType: 'blob' }),
  get: (id) => request.get(`/users/${id}`),
  create: (data) => request.post('/users', data),
  update: (id, data) => request.put(`/users/${id}`, data),
  updateMe: (formData) => request.put('/users/me', formData, { headers: { 'Content-Type': 'multipart/form-data' } }),
  delete: (id) => request.delete(`/users/${id}`),
  listInferenceKeys: () => request.get('/users/me/inference-keys'),
  createInferenceKey: (data) => request.post('/users/me/inference-keys', data || {}),
  ensureInferenceKey: () => request.post('/users/me/inference-keys/ensure'),
  revealInferenceKey: (id) => request.get(`/users/me/inference-keys/${id}`),
  revokeInferenceKey: (id) => request.delete(`/users/me/inference-keys/${id}`)
}

// 微调模型
export const modelsApi = {
  list: (params) => request.get('/models', { params }),
  listAll: () => request.get('/models/options'),
  syncReal: () => request.post('/models/sync-real'),
  get: (id) => request.get(`/models/${id}`),
  listFiles: (id) => request.get(`/models/${id}/files`),
  downloadFile: (id, file) => request.get(`/models/${id}/download`, {
    params: { file },
    responseType: 'blob',
    timeout: 3600000
  }),
  downloadArchive: (id) => request.get(`/models/${id}/download`, {
    responseType: 'blob',
    timeout: 3600000
  }),
  createDownloadTicket: (id) => request.post(`/models/${id}/download-ticket`),
  chat: (id, data) => request.post(`/models/${id}/chat`, data, { timeout: 180000 }),
  deploy: (id, data) => request.post(`/models/${id}/deploy`, data || {}, { timeout: 360000 }),
  undeploy: (id) => request.post(`/models/${id}/undeploy`),
  updateMetadata: (id, data) => request.patch(`/models/${id}/metadata`, data),
  delete: (id) => request.delete(`/models/${id}`)
}

// 模型评估
export const evaluationsApi = {
  list: (params) => request.get('/evaluations', { params }),
  get: (id) => request.get(`/evaluations/${id}`),
  create: (data) => request.post('/evaluations', data),
  stop: (id) => request.post(`/evaluations/${id}/stop`)
}

// 多模型对比评估（baseline vs finetuned、裁判、人工评审、报告）
export const comparativeEvalApi = {
  meta: () => request.get('/comparative-eval/meta'),
  listTasks: (params) => request.get('/comparative-eval/tasks', { params }),
  createTask: (data) => request.post('/comparative-eval/tasks', data),
  deleteTask: (taskId) => request.delete(`/comparative-eval/tasks/${taskId}`),
  ingestFromDataset: (taskId, data) =>
    request.post(`/comparative-eval/tasks/${taskId}/ingest-from-dataset`, data),
  stopTask: (taskId) => request.post(`/comparative-eval/tasks/${taskId}/stop`),
  getTask: (taskId) => request.get(`/comparative-eval/tasks/${taskId}`),
  listSamples: (taskId, params) => request.get(`/comparative-eval/tasks/${taskId}/samples`, { params }),
  getSample: (taskId, sampleId) => request.get(`/comparative-eval/tasks/${taskId}/samples/${sampleId}`),
  humanReview: (taskId, sampleId, data) =>
    request.post(`/comparative-eval/tasks/${taskId}/samples/${sampleId}/human-review`, data),
  mockJudge: (taskId, data) => request.post(`/comparative-eval/tasks/${taskId}/mock-llm-judge`, data || {}),
  refreshSummary: (taskId) => request.post(`/comparative-eval/tasks/${taskId}/refresh-summary`),
  getReport: (taskId) => request.get(`/comparative-eval/tasks/${taskId}/report`),
  downloadReport: (taskId) =>
    request.get(`/comparative-eval/tasks/${taskId}/report`, { params: { download: true } }),
  listRemoteLlmConfigs: () => request.get('/comparative-eval/remote-llm-configs'),
  createRemoteLlmConfig: (data) => request.post('/comparative-eval/remote-llm-configs', data),
  updateRemoteLlmConfig: (id, data) => request.put(`/comparative-eval/remote-llm-configs/${id}`, data),
  deleteRemoteLlmConfig: (id) => request.delete(`/comparative-eval/remote-llm-configs/${id}`),
  testRemoteLlmConfig: (id) => request.post(`/comparative-eval/remote-llm-configs/${id}/test`)
}

// 系统监控
export const systemApi = {
  getStats: () => request.get('/system/stats')
}

// 操作审计
export const auditApi = {
  list: (params) => request.get('/audit', { params })
}

// 提示词模板
export const promptTemplatesApi = {
  meta: () => request.get('/prompt-templates/meta'),
  list: (params) => request.get('/prompt-templates', { params }),
  listOptions: (params) => request.get('/prompt-templates/options', { params }),
  get: (id) => request.get(`/prompt-templates/${id}`),
  create: (data) => request.post('/prompt-templates', data),
  update: (id, data) => request.put(`/prompt-templates/${id}`, data),
  delete: (id) => request.delete(`/prompt-templates/${id}`),
  preview: (id, data) => request.post(`/prompt-templates/${id}/preview`, data)
}

// 能力分类
export const capabilitiesApi = {
  list: () => request.get('/capabilities'),
  listOptions: () => request.get('/capabilities/options'),
  get: (id) => request.get(`/capabilities/${id}`),
  create: (data) => request.post('/capabilities', data),
  update: (id, data) => request.put(`/capabilities/${id}`, data),
  delete: (id) => request.delete(`/capabilities/${id}`)
}

// 业务场景
export const scenariosApi = {
  list: () => request.get('/scenarios'),
  listOptions: () => request.get('/scenarios/options'),
  get: (id) => request.get(`/scenarios/${id}`),
  create: (data) => request.post('/scenarios', data),
  update: (id, data) => request.put(`/scenarios/${id}`, data),
  delete: (id) => request.delete(`/scenarios/${id}`)
}

// 模型调度
export const scheduleApi = {
  chat: (data) => request.post('/schedule/chat/completions', data, { timeout: 195000 }),
  requests: (params) => request.get('/schedule/requests', { params }),
  getCandidates: (params) => request.get('/schedule/candidates', { params }),
  schedule: (params) => request.get('/schedule/schedule', { params }),
  getGpuLoad: () => request.get('/schedule/gpu-load')
}

// 算力节点
export const computeNodesApi = {
  list: (params) => request.get('/compute-nodes', { params }),
  listOptions: () => request.get('/compute-nodes/options'),
  syncReal: () => request.post('/compute-nodes/sync-real'),
  get: (id) => request.get(`/compute-nodes/${id}`),
  getStats: (id) => request.get(`/compute-nodes/${id}/stats`),
  getGpuUsage: (id) => request.get(`/compute-nodes/${id}/gpu-usage`),
  create: (data) => request.post('/compute-nodes', data),
  update: (id, data) => request.patch(`/compute-nodes/${id}`, data),
  delete: (id) => request.delete(`/compute-nodes/${id}`)
}

// 语义路由
export const semanticRouteApi = {
  route: (params) => request.post('/semantic-route/route', null, { params }),
  routeByBody: (data) => request.post('/semantic-route/route', data),
  listRules: () => request.get('/semantic-route/rules'),
  createRule: (data) => request.post('/semantic-route/rules', data),
  updateRule: (id, data) => request.put(`/semantic-route/rules/${id}`, data),
  deleteRule: (id) => request.delete(`/semantic-route/rules/${id}`)
}

// 通知
export const notificationsApi = {
  listMine: (params) => request.get('/notifications/mine', { params }),
  getUnreadCount: () => request.get('/notifications/mine/unread-count'),
  markRead: (id) => request.post(`/notifications/mine/${id}/read`),
  markAllRead: () => request.post('/notifications/mine/read-all'),
  list: (params) => request.get('/notifications', { params }),
  create: (data) => request.post('/notifications', data),
  delete: (id) => request.delete(`/notifications/${id}`)
}

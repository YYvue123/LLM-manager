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
  getGpuUsage: () => request.get('/dashboard/gpu-usage')
}

// 数据集
export const datasetsApi = {
  list: (params) => request.get('/datasets', { params }),
  get: (id) => request.get(`/datasets/${id}`),
  preview: (id, limit = 5) => request.get(`/datasets/${id}/preview`, { params: { limit } }),
  download: (id) => request.get(`/datasets/${id}/download`, { responseType: 'blob' }),
  upload: (file, name, description, onUploadProgress) => {
    const form = new FormData()
    form.append('file', file)
    form.append('name', name || '')
    form.append('description', description || '')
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
  retry: (id) => request.post(`/tasks/${id}/retry`),
  delete: (id) => request.delete(`/tasks/${id}`),
  downloadCheckpoint: (taskId, step) =>
    request.get(`/tasks/${taskId}/checkpoint/${step}/download`, { responseType: 'blob' }),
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
  delete: (id) => request.delete(`/users/${id}`)
}

// 微调模型
export const modelsApi = {
  list: (params) => request.get('/models', { params }),
  listAll: () => request.get('/models/options'),
  get: (id) => request.get(`/models/${id}`),
  listFiles: (id) => request.get(`/models/${id}/files`),
  downloadFile: (id, file) => request.get(`/models/${id}/download`, { params: { file }, responseType: 'blob' }),
  chat: (id, data) => request.post(`/models/${id}/chat`, data),
  deploy: (id, data) => request.post(`/models/${id}/deploy`, data || {}),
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

// 系统监控
export const systemApi = {
  getStats: () => request.get('/system/stats')
}

// 操作审计
export const auditApi = {
  list: (params) => request.get('/audit', { params })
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
  getCandidates: (params) => request.get('/schedule/candidates', { params }),
  schedule: (params) => request.get('/schedule/schedule', { params }),
  getGpuLoad: () => request.get('/schedule/gpu-load')
}

// 算力节点
export const computeNodesApi = {
  list: (params) => request.get('/compute-nodes', { params }),
  listOptions: () => request.get('/compute-nodes/options'),
  get: (id) => request.get(`/compute-nodes/${id}`),
  getStats: (id) => request.get(`/compute-nodes/${id}/stats`),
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

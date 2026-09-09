import { createRouter, createWebHistory } from 'vue-router'
import { useUserStore } from '@/stores/user'

const routes = [
  {
    path: '/login',
    name: 'Login',
    component: () => import('@/views/Login.vue'),
    meta: { public: true, title: '登录' }
  },
  {
    path: '/',
    component: () => import('@/layouts/MainLayout.vue'),
    redirect: '/dashboard',
    children: [
      { path: 'dashboard', name: 'Dashboard', component: () => import('@/views/Dashboard.vue'), meta: { permission: 'dashboard:view', title: '仪表盘' } },
      { path: 'datasets', name: 'Datasets', component: () => import('@/views/Datasets.vue'), meta: { permission: 'dataset:list', title: '数据集' } },
      { path: 'system-monitor', name: 'SystemMonitor', component: () => import('@/views/SystemMonitor.vue'), meta: { permission: 'system_monitor:view', title: '系统监控' } },
      { path: 'base-models', name: 'BaseModels', component: () => import('@/views/BaseModels.vue'), meta: { permission: 'base_model:list', title: '基础模型' } },
      { path: 'tasks', name: 'Tasks', component: () => import('@/views/Tasks.vue'), meta: { permission: 'task:list', title: '训练任务管理' } },
      { path: 'experiments', name: 'Experiments', component: () => import('@/views/Experiments.vue'), meta: { permission: ['experiment:list', 'task_template:list'], title: '实验对比管理' } },
      { path: 'models', name: 'Models', component: () => import('@/views/Models.vue'), meta: { permission: 'model:list', title: '微调完成的模型' } },
      { path: 'evaluations', name: 'Evaluations', component: () => import('@/views/Evaluations.vue'), meta: { permission: 'model:evaluate', title: '自动化模型评估' } },
      { path: 'comparative-eval', name: 'ComparativeEvalList', component: () => import('@/views/ComparativeEvalList.vue'), meta: { permission: 'model:comparative_eval', title: '人工模型评估' } },
      { path: 'comparative-eval/:taskId', name: 'ComparativeEvalWorkspace', component: () => import('@/views/ComparativeEvalWorkspace.vue'), meta: { permission: 'model:comparative_eval', title: '人工模型评估工作台' } },
      { path: 'prompt-templates', name: 'PromptTemplateManage', component: () => import('@/views/PromptTemplateManage.vue'), meta: { permission: 'prompt_template:list', title: '提示词模板管理' } },
      { path: 'capabilities', name: 'CapabilityManage', component: () => import('@/views/CapabilityManage.vue'), meta: { permission: 'capability:list', title: '能力分类' } },
      { path: 'scenarios', name: 'ScenarioManage', component: () => import('@/views/ScenarioManage.vue'), meta: { permission: 'scenario:list', title: '业务场景' } },
      { path: 'schedule', name: 'ModelSchedule', component: () => import('@/views/ModelSchedule.vue'), meta: { permission: 'schedule:view', title: '模型调度' } },
      { path: 'compute-nodes', name: 'ComputeNodes', component: () => import('@/views/ComputeNodes.vue'), meta: { permission: 'compute_node:list', title: '算力节点' } },
      { path: 'evaluations/:id', name: 'EvaluationDetail', component: () => import('@/views/EvaluationDetail.vue'), meta: { permission: 'model:evaluate', title: '评估报告' } },
      { path: 'notifications', name: 'NotificationManage', component: () => import('@/views/NotificationManage.vue'), meta: { permission: 'notification:list', title: '通知管理' } },
      { path: 'permissions', name: 'RolePermission', component: () => import('@/views/RolePermission.vue'), meta: { permission: 'role:list', title: '权限管理' } },
      // 个人中心：登录即可访问，不纳入权限管理（无 meta.permission）
      { path: 'profile', name: 'Profile', component: () => import('@/views/Profile.vue'), meta: { title: '个人中心' } },
      { path: 'users', name: 'Users', component: () => import('@/views/Users.vue'), meta: { permission: 'user:list', title: '用户管理' } },
      { path: 'audit', name: 'AuditLog', component: () => import('@/views/AuditLog.vue'), meta: { permission: 'audit:list', title: '操作审计' } },
      { path: 'api-docs', name: 'ApiDocs', component: () => import('@/views/ApiDocs.vue'), meta: { title: '接口文档' } }
    ]
  },
  {
    path: '/:pathMatch(.*)*',
    name: 'NotFound',
    component: () => import('@/layouts/MainLayout.vue'),
    children: [
      { path: '', name: 'NotFoundPage', component: () => import('@/views/NotFound.vue'), meta: { title: '页面不存在' } }
    ]
  }
]

function hasRoutePermission(userStore, permission) {
  if (Array.isArray(permission)) {
    return userStore.hasAnyPermission(...permission)
  }
  return userStore.hasPermission(permission)
}

const router = createRouter({
  history: createWebHistory(),
  routes
})

router.beforeEach((to, _from, next) => {
  const userStore = useUserStore()
  if (!to.meta.public && !userStore.isLoggedIn()) {
    next({ path: '/login', query: { redirect: to.fullPath } })
  } else if (to.path === '/login' && userStore.isLoggedIn()) {
    next('/dashboard')
  } else if (to.meta.permission && !hasRoutePermission(userStore, to.meta.permission)) {
    next('/dashboard')
  } else {
    next()
  }
})

router.afterEach((to) => {
  const title = to.meta.title
  document.title = title ? `${title} - LLM 微调平台` : 'LLM 微调平台'
})

export default router

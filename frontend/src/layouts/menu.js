/** 侧栏菜单：一级为功能分类，二级为现有页面 */
export const MENU_GROUPS = [
  {
    index: 'overview',
    title: '工作台',
    icon: 'DataAnalysis',
    children: [
      { index: '/dashboard', title: '仪表盘', icon: 'DataAnalysis', permission: 'dashboard:view' }
    ]
  },
  {
    index: 'assets',
    title: '数据与模型',
    icon: 'FolderOpened',
    children: [
      { index: '/datasets', title: '数据集', icon: 'FolderOpened', permission: 'dataset:list' },
      { index: '/base-models', title: '基础模型', icon: 'Connection', permission: 'base_model:list' },
      { index: '/models', title: '微调完成的模型', icon: 'Box', permission: 'model:list' },
      { index: '/prompt-templates', title: '提示词模板管理', icon: 'Document', permission: 'prompt_template:list' }
    ]
  },
  {
    index: 'training',
    title: '训练与实验',
    icon: 'VideoPlay',
    children: [
      { index: '/tasks', title: '训练任务管理', icon: 'VideoPlay', permission: 'task:list' },
      {
        index: '/experiments',
        title: '实验对比管理',
        icon: 'Grid',
        permission: ['experiment:list', 'task_template:list']
      }
    ]
  },
  {
    index: 'evaluation',
    title: '模型评估',
    icon: 'DataLine',
    children: [
      { index: '/evaluations', title: '自动化模型评估', icon: 'DataLine', permission: 'model:evaluate', match: '/evaluations' },
      { index: '/comparative-eval', title: '人工模型评估', icon: 'Histogram', permission: 'model:comparative_eval', match: '/comparative-eval' }
    ]
  },
  {
    index: 'inference',
    title: '推理与调度',
    icon: 'Aim',
    children: [
      { index: '/schedule', title: '模型调度', icon: 'Aim', permission: 'schedule:view' },
      { index: '/capabilities', title: '能力分类', icon: 'CollectionTag', permission: 'capability:list' },
      { index: '/scenarios', title: '业务场景', icon: 'Opportunity', permission: 'scenario:list' }
    ]
  },
  {
    index: 'ops',
    title: '算力与监控',
    icon: 'Monitor',
    children: [
      { index: '/compute-nodes', title: '算力节点', icon: 'Cpu', permission: 'compute_node:list' },
      { index: '/system-monitor', title: '系统监控', icon: 'Monitor', permission: 'system_monitor:view' }
    ]
  },
  {
    index: 'system',
    title: '系统管理',
    icon: 'Setting',
    children: [
      { index: '/users', title: '用户管理', icon: 'Avatar', permission: 'user:list' },
      { index: '/permissions', title: '权限管理', icon: 'Key', permission: 'role:list' },
      { index: '/notifications', title: '通知管理', icon: 'Bell', permission: 'notification:list' },
      { index: '/audit', title: '操作审计', icon: 'DocumentChecked', permission: 'audit:list' },
      { index: '/api-docs', title: '接口文档', icon: 'DocumentCopy', permission: null },
      { index: '/profile', title: '个人中心', icon: 'User', permission: null }
    ]
  }
]

export function itemMatchesPath(item, path) {
  const prefix = item.match || item.index
  if (prefix === '/') return path === '/'
  return path === item.index || path.startsWith(`${prefix}/`)
}

export function findMenuContext(path) {
  for (const group of MENU_GROUPS) {
    const child = group.children.find((c) => itemMatchesPath(c, path))
    if (child) return { group, child }
  }
  return null
}

export function canSeeMenuItem(hasPermission, hasAnyPermission, item) {
  if (!item.permission) return true
  if (Array.isArray(item.permission)) return hasAnyPermission(...item.permission)
  return hasPermission(item.permission)
}

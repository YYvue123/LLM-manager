import { createRouter, createWebHistory } from 'vue-router'
import { useUserStore } from '@/stores/user'

const routes = [
  {
    path: '/login',
    name: 'Login',
    component: () => import('@/views/Login.vue'),
    meta: { public: true }
  },
  {
    path: '/',
    component: () => import('@/layouts/MainLayout.vue'),
    redirect: '/dashboard',
    children: [
      { path: 'dashboard', name: 'Dashboard', component: () => import('@/views/Dashboard.vue') },
      { path: 'datasets', name: 'Datasets', component: () => import('@/views/Datasets.vue') },
      { path: 'system-monitor', name: 'SystemMonitor', component: () => import('@/views/SystemMonitor.vue'), meta: { permission: 'system_monitor:view' } },
      { path: 'base-models', name: 'BaseModels', component: () => import('@/views/BaseModels.vue') },
      { path: 'tasks', name: 'Tasks', component: () => import('@/views/Tasks.vue') },
      { path: 'models', name: 'Models', component: () => import('@/views/Models.vue') },
      { path: 'notifications', name: 'NotificationManage', component: () => import('@/views/NotificationManage.vue'), meta: { adminOnly: true } },
      { path: 'permissions', name: 'RolePermission', component: () => import('@/views/RolePermission.vue'), meta: { permission: 'role:list' } },
      { path: 'users', name: 'Users', component: () => import('@/views/Users.vue') }
    ]
  }
]

const router = createRouter({
  history: createWebHistory(),
  routes
})

router.beforeEach((to, _from, next) => {
  const userStore = useUserStore()
  if (!to.meta.public && !userStore.isLoggedIn()) {
    next('/login')
  } else if (to.path === '/login' && userStore.isLoggedIn()) {
    next('/dashboard')
  } else if (to.meta.adminOnly && !userStore.hasPermission('notification:list')) {
    next('/dashboard')
  } else if (to.meta.permission && !userStore.hasPermission(to.meta.permission)) {
    next('/dashboard')
  } else {
    next()
  }
})

export default router

<template>
  <el-container class="main-layout">
    <el-aside width="220px" class="aside">
      <div class="logo">
        <el-icon><Cpu /></el-icon>
        <span>LLM 微调平台</span>
      </div>
      <el-menu
        :default-active="$route.path"
        router
        :background-color="menuBg"
        text-color="#bfcbd9"
        active-text-color="var(--color-primary)"
      >
        <el-menu-item index="/dashboard">
          <el-icon><DataAnalysis /></el-icon>
          <span>仪表盘</span>
        </el-menu-item>
        <el-menu-item index="/datasets">
          <el-icon><FolderOpened /></el-icon>
          <span>数据集</span>
        </el-menu-item>
        <el-menu-item index="/base-models">
          <el-icon><Connection /></el-icon>
          <span>基础模型</span>
        </el-menu-item>
        <el-menu-item index="/tasks">
          <el-icon><VideoPlay /></el-icon>
          <span>任务管理</span>
        </el-menu-item>
        <el-menu-item index="/models">
          <el-icon><Box /></el-icon>
          <span>微调模型</span>
        </el-menu-item>
        <el-menu-item v-if="userStore.hasPermission('system_monitor:view')" index="/system-monitor">
          <el-icon><Monitor /></el-icon>
          <span>系统监控</span>
        </el-menu-item>
        <el-menu-item v-if="userStore.hasPermission('notification:list')" index="/notifications">
          <el-icon><Bell /></el-icon>
          <span>通知管理</span>
        </el-menu-item>
        <el-menu-item v-if="userStore.hasPermission('role:list')" index="/permissions">
          <el-icon><Key /></el-icon>
          <span>权限管理</span>
        </el-menu-item>
        <el-menu-item v-if="userStore.hasPermission('audit:list')" index="/audit">
          <el-icon><DocumentChecked /></el-icon>
          <span>操作审计</span>
        </el-menu-item>
        <el-menu-item index="/users">
          <el-icon><User /></el-icon>
          <span>用户管理</span>
        </el-menu-item>
      </el-menu>
    </el-aside>
    <el-container>
      <el-header class="header">
        <div class="header-right">
          <el-tooltip :content="themeStore.isDark ? '切换亮色' : '切换暗色'" placement="bottom">
            <el-button :icon="themeStore.isDark ? Sunny : Moon" circle size="small" @click="themeStore.toggle" />
          </el-tooltip>
          <NotificationCenter />
          <el-tag v-if="userStore.isAdmin()" type="danger" size="small">管理员</el-tag>
          <el-tag v-else-if="userStore.roleCode === 'researcher'" type="success" size="small">研究员</el-tag>
          <el-tag v-else type="info" size="small">访客</el-tag>
          <span class="username">{{ userStore.username }}</span>
          <el-button type="danger" plain size="small" @click="handleLogout">退出</el-button>
        </div>
      </el-header>
      <el-main class="main">
        <el-breadcrumb v-if="breadcrumbs.length" class="breadcrumb" separator="/">
          <el-breadcrumb-item v-for="(item, i) in breadcrumbs" :key="item.path">
            <router-link v-if="i < breadcrumbs.length - 1" :to="item.path">{{ item.title }}</router-link>
            <span v-else>{{ item.title }}</span>
          </el-breadcrumb-item>
        </el-breadcrumb>
        <router-view v-slot="{ Component }">
          <Suspense>
            <component :is="Component" />
            <template #fallback>
              <div class="loading-wrap">
                <el-icon class="is-loading" :size="32"><Loading /></el-icon>
                <p>加载中...</p>
              </div>
            </template>
          </Suspense>
        </router-view>
      </el-main>
    </el-container>
  </el-container>
</template>

<script setup>
import { onMounted, computed } from 'vue'
import { Sunny, Moon, Monitor, DocumentChecked } from '@element-plus/icons-vue'
import NotificationCenter from '@/components/NotificationCenter.vue'
import { useUserStore } from '@/stores/user'
import { useThemeStore } from '@/stores/theme'
import { useRouter, useRoute } from 'vue-router'

const userStore = useUserStore()
const themeStore = useThemeStore()
const router = useRouter()
const route = useRoute()

const menuBg = computed(() => themeStore.isDark ? '#0f172a' : '#1e293b')

const breadcrumbs = computed(() => {
  return route.matched
    .filter(r => r.meta?.title)
    .map((r, i) => {
      const segments = route.matched.slice(0, i + 1).map(m => m.path)
      const path = segments.join('/').replace(/\/+/g, '/').replace(/\/$/, '') || '/'
      return { title: r.meta.title, path }
    })
})

onMounted(() => {
  userStore.fetchUserInfo()
})

function handleLogout() {
  userStore.logout()
  router.push('/login')
}
</script>

<style scoped>
.main-layout {
  height: 100vh;
}
.aside {
  background: var(--bg-sidebar);
  transition: background var(--transition-normal);
  border-right: none !important;
  box-shadow: none !important;
}
.aside :deep(.el-menu) {
  border-right: none !important;
}
.logo {
  height: 60px;
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 8px;
  color: #fff;
  font-size: 16px;
  font-weight: 600;
}
.header {
  background: var(--bg-header);
  display: flex;
  align-items: center;
  justify-content: flex-end;
  padding: 0 24px;
  transition: background var(--transition-normal);
  border-bottom: 1px solid var(--border-color);
  box-shadow: 0 1px 3px rgba(0, 0, 0, 0.06);
}
.header-right {
  display: flex;
  align-items: center;
  gap: 16px;
}
.username {
  color: var(--text-secondary);
  font-size: 14px;
}
.main {
  background: var(--bg-page);
  padding: 20px;
  overflow-y: auto;
  transition: background var(--transition-normal);
}
.breadcrumb {
  margin-bottom: 16px;
  font-size: 14px;
}
.breadcrumb :deep(.el-breadcrumb__item:last-child .el-breadcrumb__inner) {
  color: var(--text-secondary);
  font-weight: 500;
}
.breadcrumb :deep(.el-breadcrumb__inner a) {
  color: var(--text-secondary);
  font-weight: 400;
}
.breadcrumb :deep(.el-breadcrumb__inner a:hover) {
  color: var(--color-primary);
}
.loading-wrap {
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  padding: 80px;
  color: var(--text-secondary);
}
</style>

<template>
  <el-container class="main-layout">
    <el-aside width="220px" class="aside">
      <div class="logo">
        <el-icon><Cpu /></el-icon>
        <span>LLM 微调平台</span>
      </div>
      <div class="menu-scroll">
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
          <span>训练任务管理</span>
        </el-menu-item>
        <el-menu-item v-if="userStore.hasPermission('task:list')" index="/experiments">
          <el-icon><Grid /></el-icon>
          <span>实验对比管理</span>
        </el-menu-item>
        <el-menu-item index="/models">
          <el-icon><Box /></el-icon>
          <span>微调完成的模型</span>
        </el-menu-item>
        <el-menu-item v-if="userStore.hasPermission('model:evaluate')" index="/evaluations">
          <el-icon><DataLine /></el-icon>
          <span>自动化模型评估</span>
        </el-menu-item>
        <el-menu-item v-if="userStore.hasPermission('model:comparative_eval')" index="/comparative-eval">
          <el-icon><Histogram /></el-icon>
          <span>人工模型评估</span>
        </el-menu-item>
        <el-menu-item v-if="userStore.hasPermission('prompt_template:list')" index="/prompt-templates">
          <el-icon><Document /></el-icon>
          <span>提示词模板管理</span>
        </el-menu-item>
        <el-menu-item v-if="userStore.hasPermission('capability:list')" index="/capabilities">
          <el-icon><CollectionTag /></el-icon>
          <span>能力分类</span>
        </el-menu-item>
        <el-menu-item v-if="userStore.hasPermission('scenario:list')" index="/scenarios">
          <el-icon><Opportunity /></el-icon>
          <span>业务场景</span>
        </el-menu-item>
        <el-menu-item v-if="userStore.hasPermission('schedule:view')" index="/schedule">
          <el-icon><Aim /></el-icon>
          <span>模型调度</span>
        </el-menu-item>
        <el-menu-item v-if="userStore.hasPermission('compute_node:list')" index="/compute-nodes">
          <el-icon><Cpu /></el-icon>
          <span>算力节点</span>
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
        <el-menu-item index="/profile">
          <el-icon><User /></el-icon>
          <span>个人中心</span>
        </el-menu-item>
        <el-menu-item index="/users">
          <el-icon><Avatar /></el-icon>
          <span>用户管理</span>
        </el-menu-item>
      </el-menu>
      </div>
    </el-aside>
    <el-container>
      <el-header class="header">
        <div class="header-left">
          <el-breadcrumb v-if="breadcrumbs.length" class="breadcrumb" separator="/">
            <el-breadcrumb-item v-for="(item, i) in breadcrumbs" :key="item.path">
              <router-link v-if="i < breadcrumbs.length - 1" :to="item.path">{{ item.title }}</router-link>
              <span v-else>{{ item.title }}</span>
            </el-breadcrumb-item>
          </el-breadcrumb>
        </div>
        <div class="header-right">
          <el-tooltip :content="themeStore.isDark ? '切换亮色' : '切换暗色'" placement="bottom">
            <el-button :icon="themeStore.isDark ? Sunny : Moon" circle size="small" @click="themeStore.toggle" />
          </el-tooltip>
          <NotificationCenter />
          <el-tag v-if="userStore.isAdmin()" type="danger" size="small">管理员</el-tag>
          <el-tag v-else-if="userStore.roleCode === 'researcher'" type="success" size="small">研究员</el-tag>
          <el-tag v-else type="info" size="small">访客</el-tag>
          <el-dropdown trigger="click" class="user-dropdown" @command="handleUserCommand">
            <span class="user-trigger">
              <el-avatar :size="32" :src="userStore.avatarDisplayUrl" class="header-avatar">
                {{ (userStore.displayName || userStore.username || 'U').charAt(0).toUpperCase() }}
              </el-avatar>
              <span class="username">{{ userStore.displayName || userStore.username }}</span>
              <el-icon class="el-icon--right"><ArrowDown /></el-icon>
            </span>
            <template #dropdown>
              <el-dropdown-menu>
                <el-dropdown-item command="profile">
                  <el-icon><User /></el-icon>
                  个人设置
                </el-dropdown-item>
                <el-dropdown-item command="logout" divided>
                  <el-icon><SwitchButton /></el-icon>
                  退出登录
                </el-dropdown-item>
              </el-dropdown-menu>
            </template>
          </el-dropdown>
        </div>
      </el-header>
      <el-main class="main">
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
import { Sunny, Moon, Monitor, Document, DocumentChecked, ArrowDown, User, Avatar, SwitchButton, Grid, DataLine, Histogram, CollectionTag, Opportunity, Aim, Cpu, Loading } from '@element-plus/icons-vue'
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

function handleUserCommand(cmd) {
  if (cmd === 'profile') {
    router.push('/profile')
  } else if (cmd === 'logout') {
    userStore.logout()
    router.push('/login')
  }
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
  display: flex;
  flex-direction: column;
  overflow: hidden;
}
.menu-scroll {
  flex: 1;
  overflow-y: auto;
  scrollbar-width: thin;
  scrollbar-color: rgba(255, 255, 255, 0.18) transparent;
}
.menu-scroll::-webkit-scrollbar {
  width: 6px;
}
.menu-scroll::-webkit-scrollbar-thumb {
  background: rgba(255, 255, 255, 0.18);
  border-radius: 6px;
}
.menu-scroll::-webkit-scrollbar-thumb:hover {
  background: rgba(255, 255, 255, 0.3);
}
.menu-scroll::-webkit-scrollbar-button {
  display: none;
  width: 0;
  height: 0;
}
.aside :deep(.el-menu) {
  border-right: none !important;
}
.logo {
  height: 60px;
  flex-shrink: 0;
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
  justify-content: space-between;
  padding: 0 24px;
  transition: background var(--transition-normal);
  border-bottom: 1px solid var(--border-color);
  box-shadow: 0 1px 3px rgba(0, 0, 0, 0.06);
}
.header-left {
  display: flex;
  align-items: center;
  min-width: 0;
  flex: 1;
}
.header-right {
  display: flex;
  align-items: center;
  gap: 16px;
}
.user-dropdown {
  cursor: pointer;
}
.user-trigger {
  display: flex;
  align-items: center;
  gap: 8px;
}
.header-avatar {
  flex-shrink: 0;
  background: var(--el-color-primary);
}
.username {
  color: var(--text-secondary);
  font-size: 14px;
  max-width: 120px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.main {
  background: var(--bg-page);
  padding: 20px;
  overflow-y: auto;
  transition: background var(--transition-normal);
}
.breadcrumb {
  font-size: 14px;
  line-height: 1;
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

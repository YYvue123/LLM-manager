import { defineStore } from 'pinia'
import { ref, computed } from 'vue'
import { usersApi } from '@/api'

const TOKEN_KEY = 'llm_token'
const USERNAME_KEY = 'llm_username'
const ROLE_KEY = 'llm_role'

export const useUserStore = defineStore('user', () => {
  const token = ref(localStorage.getItem(TOKEN_KEY) || '')
  const username = ref(localStorage.getItem(USERNAME_KEY) || '')
  const role = ref(localStorage.getItem(ROLE_KEY) || 'viewer')
  const permissions = ref([])
  const dataScope = ref('all')
  const roleCode = ref(role.value)

  function setAuth(accessToken, name, userRole = 'viewer') {
    token.value = accessToken
    username.value = name
    role.value = userRole
    roleCode.value = userRole
    localStorage.setItem(TOKEN_KEY, accessToken)
    localStorage.setItem(USERNAME_KEY, name)
    localStorage.setItem(ROLE_KEY, userRole)
  }

  function setUserInfo(info) {
    if (info.permissions) permissions.value = info.permissions
    if (info.data_scope) dataScope.value = info.data_scope
    if (info.role_code) {
      roleCode.value = info.role_code
      role.value = info.role_code
    }
  }

  function logout() {
    token.value = ''
    username.value = ''
    role.value = 'viewer'
    roleCode.value = 'viewer'
    permissions.value = []
    dataScope.value = 'all'
    localStorage.removeItem(TOKEN_KEY)
    localStorage.removeItem(USERNAME_KEY)
    localStorage.removeItem(ROLE_KEY)
  }

  async function fetchUserInfo() {
    if (!token.value) return
    try {
      const info = await usersApi.getMe()
      setUserInfo(info)
    } catch (_) {
      permissions.value = []
      dataScope.value = 'all'
    }
  }

  const isLoggedIn = () => !!token.value
  const isAdmin = () => roleCode.value === 'admin' || role.value === 'admin'

  /** 检查是否拥有指定权限 */
  function hasPermission(perm) {
    if (isAdmin()) return true
    return Array.isArray(permissions.value) && permissions.value.includes(perm)
  }

  /** 检查是否有任一权限 */
  function hasAnyPermission(...perms) {
    if (isAdmin()) return true
    return perms.some((p) => hasPermission(p))
  }

  /** 是否仅能看到自己的数据 */
  const isDataScopeOwn = computed(() => dataScope.value === 'own')

  return {
    token,
    username,
    role,
    roleCode,
    permissions,
    dataScope,
    setAuth,
    setUserInfo,
    logout,
    fetchUserInfo,
    isLoggedIn,
    isAdmin,
    hasPermission,
    hasAnyPermission,
    isDataScopeOwn
  }
})

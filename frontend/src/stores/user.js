import { defineStore } from 'pinia'
import { ref } from 'vue'

const TOKEN_KEY = 'llm_token'
const USERNAME_KEY = 'llm_username'
const ROLE_KEY = 'llm_role'

export const useUserStore = defineStore('user', () => {
  const token = ref(localStorage.getItem(TOKEN_KEY) || '')
  const username = ref(localStorage.getItem(USERNAME_KEY) || '')
  const role = ref(localStorage.getItem(ROLE_KEY) || 'user')

  function setAuth(accessToken, name, userRole = 'user') {
    token.value = accessToken
    username.value = name
    role.value = userRole
    localStorage.setItem(TOKEN_KEY, accessToken)
    localStorage.setItem(USERNAME_KEY, name)
    localStorage.setItem(ROLE_KEY, userRole)
  }

  function logout() {
    token.value = ''
    username.value = ''
    role.value = 'user'
    localStorage.removeItem(TOKEN_KEY)
    localStorage.removeItem(USERNAME_KEY)
    localStorage.removeItem(ROLE_KEY)
  }

  const isLoggedIn = () => !!token.value
  const isAdmin = () => role.value === 'admin'

  return { token, username, role, setAuth, logout, isLoggedIn, isAdmin }
})

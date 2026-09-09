<template>
  <div class="api-docs-page">
    <el-card class="public-api-card" shadow="never">
      <template #header>
        <div class="card-head">
          <span>模型调用公共 API</span>
          <el-tag type="warning" size="small">使用个人推理 Key 或 INFERENCE_API_KEY，不是登录 Token</el-tag>
        </div>
      </template>
      <el-alert
        title="外部脚本请走这一组接口。密钥在「个人中心」生成（也可使用环境变量 INFERENCE_API_KEY），只保存在可信服务端。"
        type="warning"
        :closable="false"
        show-icon
      />
      <el-descriptions :column="1" border class="endpoint-desc">
        <el-descriptions-item label="列出模型">
          <code>GET {{ origin }}/inference/v1/models</code>
        </el-descriptions-item>
        <el-descriptions-item label="对话推理">
          <code>POST {{ origin }}/inference/v1/chat/completions</code>
        </el-descriptions-item>
      </el-descriptions>
      <p class="hint">
        <code>model</code> 填已部署模型的 serving UID 即可直连；填 <code>auto</code> 由平台按负载调度（可选
        <code>strategy</code> / <code>capabilities</code> / <code>scenarios</code>）。
        401 表示 Key 无效，429 并发已满，503 无可用模型。下方 Swagger 中调试本组接口时请点 Authorize，使用
        <strong>InferenceApiKey</strong>（填个人推理 Key）。
      </p>
      <div class="example-head">
        <span>curl 示例</span>
        <el-button size="small" @click="copyExample">复制</el-button>
      </div>
      <pre class="api-example">{{ publicApiExample }}</pre>
    </el-card>

    <el-card shadow="never" class="swagger-card">
      <template #header>
        <div class="card-head">
          <span>全部接口（Swagger）</span>
          <el-link type="primary" :href="docsUrl" target="_blank">新窗口打开 /docs</el-link>
        </div>
      </template>
      <p class="hint">由 FastAPI 根据路由自动生成。平台管理接口使用登录 JWT（Authorize 中的 HTTPBearer / JWT）。</p>
      <div ref="swaggerEl" class="swagger-host" />
    </el-card>
  </div>
</template>

<script setup>
import { onBeforeUnmount, onMounted, ref } from 'vue'
import { ElMessage } from 'element-plus'
import SwaggerUI from 'swagger-ui-dist/swagger-ui-es-bundle.js'
import 'swagger-ui-dist/swagger-ui.css'

const origin = window.location.origin
const docsUrl = `${origin}/docs`
const publicApiUrl = `${origin}/inference/v1/chat/completions`
const publicApiExample = `curl '${publicApiUrl}' \\
  -H 'Authorization: Bearer YOUR_API_KEY' \\
  -H 'Content-Type: application/json' \\
  -d '{"model":"auto","strategy":"least_busy","messages":[{"role":"user","content":"你好"}],"max_tokens":256,"stream":false}'`

const swaggerEl = ref()
let swaggerRoot = null

function currentToken() {
  return localStorage.getItem('llm_token') || sessionStorage.getItem('llm_token') || ''
}

async function copyExample() {
  try {
    await navigator.clipboard.writeText(publicApiExample)
    ElMessage.success('已复制示例')
  } catch {
    ElMessage.error('复制失败')
  }
}

onMounted(() => {
  swaggerRoot = SwaggerUI({
    domNode: swaggerEl.value,
    url: '/openapi.json',
    persistAuthorization: true,
    docExpansion: 'list',
    defaultModelsExpandDepth: 0,
    tryItOutEnabled: true,
    requestInterceptor: (req) => {
      const token = currentToken()
      const url = String(req.url || '')
      const isInference = url.includes('/inference/')
      const hasAuth = req.headers && (req.headers.Authorization || req.headers.authorization)
      if (token && !isInference && url.includes('/api/') && !url.endsWith('/openapi.json') && !hasAuth) {
        req.headers = req.headers || {}
        req.headers.Authorization = `Bearer ${token}`
      }
      return req
    }
  })
})

onBeforeUnmount(() => {
  swaggerRoot = null
})
</script>

<style scoped>
.api-docs-page {
  display: flex;
  flex-direction: column;
  gap: 16px;
}
.card-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
}
.endpoint-desc {
  margin-top: 12px;
}
.hint {
  margin: 12px 0 0;
  font-size: 13px;
  color: var(--text-secondary);
  line-height: 1.6;
}
.example-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-top: 16px;
}
.api-example {
  margin: 8px 0 0;
  padding: 12px;
  border-radius: 8px;
  background: var(--el-fill-color-light);
  overflow-x: auto;
  font-size: 12px;
  line-height: 1.5;
  white-space: pre-wrap;
  word-break: break-all;
}
.swagger-host {
  min-height: 480px;
}
.swagger-host :deep(.swagger-ui) {
  font-family: inherit;
}
.swagger-host :deep(.information-container) {
  display: none;
}
.swagger-host :deep(.scheme-container) {
  background: transparent;
  box-shadow: none;
  padding: 0 0 12px;
}
</style>

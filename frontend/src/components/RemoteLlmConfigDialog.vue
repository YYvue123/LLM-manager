<template>
  <el-dialog v-model="visible" title="远程模型配置（OpenAI 兼容）" width="720px" destroy-on-close @open="onOpen">
    <div class="toolbar">
      <el-button type="primary" size="small" @click="startCreate">新建配置</el-button>
      <el-button size="small" :loading="loading" @click="load">刷新</el-button>
    </div>
    <el-table v-loading="loading" :data="items" size="small" stripe max-height="320">
      <el-table-column prop="name" label="名称" min-width="120" show-overflow-tooltip />
      <el-table-column prop="base_url" label="Base URL" min-width="160" show-overflow-tooltip />
      <el-table-column prop="model" label="Model" width="120" show-overflow-tooltip />
      <el-table-column label="密钥" width="72">
        <template #default="{ row }">
          <el-tag :type="row.has_api_key ? 'success' : 'info'" size="small">{{ row.has_api_key ? '已填' : '无' }}</el-tag>
        </template>
      </el-table-column>
      <el-table-column label="操作" width="200" fixed="right">
        <template #default="{ row }">
          <el-button link type="primary" size="small" :loading="testingId === row.id" @click="testOne(row)">测试</el-button>
          <el-button link type="primary" size="small" @click="startEdit(row)">编辑</el-button>
          <el-button link type="danger" size="small" @click="remove(row)">删除</el-button>
        </template>
      </el-table-column>
    </el-table>

    <el-dialog v-model="editVisible" :title="editId ? '编辑配置' : '新建配置'" width="520px" append-to-body destroy-on-close>
      <el-form label-width="100px">
        <el-form-item label="名称" required>
          <el-input v-model="form.name" placeholder="唯一名称，用于任务下拉" />
        </el-form-item>
        <el-form-item label="Base URL">
          <el-input v-model="form.base_url" placeholder="https://api.openai.com/v1" />
        </el-form-item>
        <el-form-item label="API Key">
          <el-input v-model="form.api_key" type="password" show-password placeholder="新建必填；编辑留空表示不修改" />
        </el-form-item>
        <el-form-item label="Model">
          <el-input v-model="form.model" placeholder="gpt-4o-mini" />
        </el-form-item>
        <el-form-item label="额外 Header">
          <el-input v-model="form.extra_headers_raw" type="textarea" rows="3" placeholder='JSON，如 {"X-Custom":"1"}' />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="editVisible = false">取消</el-button>
        <el-button type="primary" :loading="saving" @click="save">保存</el-button>
      </template>
    </el-dialog>
  </el-dialog>
</template>

<script setup>
import { ref, watch } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { comparativeEvalApi } from '@/api'

const props = defineProps({
  modelValue: { type: Boolean, default: false }
})
const emit = defineEmits(['update:modelValue', 'changed'])

const visible = ref(false)
watch(
  () => props.modelValue,
  (v) => {
    visible.value = v
  },
  { immediate: true }
)
watch(visible, (v) => emit('update:modelValue', v))

const loading = ref(false)
const items = ref([])
const testingId = ref(null)
const editVisible = ref(false)
const editId = ref(null)
const saving = ref(false)
const form = ref({
  name: '',
  base_url: 'https://api.openai.com/v1',
  api_key: '',
  model: 'gpt-4o-mini',
  extra_headers_raw: '{}'
})

async function load() {
  loading.value = true
  try {
    const res = await comparativeEvalApi.listRemoteLlmConfigs()
    items.value = res.items || []
  } catch (e) {
    items.value = []
    ElMessage.error(e.response?.data?.detail || '加载失败')
  } finally {
    loading.value = false
  }
}

function onOpen() {
  load()
}

function startCreate() {
  editId.value = null
  form.value = {
    name: '',
    base_url: 'https://api.openai.com/v1',
    api_key: '',
    model: 'gpt-4o-mini',
    extra_headers_raw: '{}'
  }
  editVisible.value = true
}

function startEdit(row) {
  editId.value = row.id
  form.value = {
    name: row.name,
    base_url: row.base_url || '',
    api_key: '',
    model: row.model || 'gpt-4o-mini',
    extra_headers_raw: JSON.stringify(row.extra_headers || {}, null, 0)
  }
  editVisible.value = true
}

function parseHeaders() {
  const raw = (form.value.extra_headers_raw || '').trim()
  if (!raw) return {}
  try {
    const o = JSON.parse(raw)
    return typeof o === 'object' && o && !Array.isArray(o) ? o : {}
  } catch {
    throw new Error('额外 Header 须为合法 JSON 对象')
  }
}

async function save() {
  const name = (form.value.name || '').trim()
  if (!name) {
    ElMessage.warning('请填写名称')
    return
  }
  let extra
  try {
    extra = parseHeaders()
  } catch (e) {
    ElMessage.error(e.message)
    return
  }
  saving.value = true
  try {
    if (editId.value) {
      const body = {
        name,
        base_url: form.value.base_url,
        model: form.value.model,
        extra_headers: extra
      }
      if ((form.value.api_key || '').trim()) body.api_key = form.value.api_key
      await comparativeEvalApi.updateRemoteLlmConfig(editId.value, body)
      ElMessage.success('已更新')
    } else {
      if (!(form.value.api_key || '').trim()) {
        ElMessage.warning('新建时请填写 API Key')
        saving.value = false
        return
      }
      await comparativeEvalApi.createRemoteLlmConfig({
        name,
        base_url: form.value.base_url,
        api_key: form.value.api_key,
        model: form.value.model,
        extra_headers: extra
      })
      ElMessage.success('已创建')
    }
    editVisible.value = false
    await load()
    emit('changed')
  } catch (e) {
    ElMessage.error(e.response?.data?.detail || '保存失败')
  } finally {
    saving.value = false
  }
}

async function testOne(row) {
  testingId.value = row.id
  try {
    const res = await comparativeEvalApi.testRemoteLlmConfig(row.id)
    if (res.ok) ElMessage.success(res.message || '连通正常')
    else ElMessage.error(res.message || `HTTP ${res.status_code}`)
  } catch (e) {
    ElMessage.error(e.response?.data?.detail || '测试失败')
  } finally {
    testingId.value = null
  }
}

async function remove(row) {
  try {
    await ElMessageBox.confirm(`确定删除「${row.name}」？`, '确认', { type: 'warning' })
  } catch {
    return
  }
  try {
    await comparativeEvalApi.deleteRemoteLlmConfig(row.id)
    ElMessage.success('已删除')
    await load()
    emit('changed')
  } catch (e) {
    ElMessage.error(e.response?.data?.detail || '删除失败')
  }
}
</script>

<style scoped>
.toolbar {
  display: flex;
  gap: 8px;
  margin-bottom: 10px;
}
</style>

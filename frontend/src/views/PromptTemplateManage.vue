<template>
  <div class="prompt-template-page">
    <div class="page-header">
      <p class="page-desc">管理部署时绑定的 System 提示词；用户侧输入由推理/业务端自行传入，不在此模板中配置</p>
      <el-button v-if="userStore.hasPermission('prompt_template:create')" type="primary" @click="openCreate">
        <el-icon><Plus /></el-icon>
        新建模板
      </el-button>
    </div>

    <el-card>
      <div class="toolbar">
        <el-input v-model="search" placeholder="搜索名称或 Code" clearable style="width: 220px" />
        <el-button type="primary" link @click="showMoreFilters = !showMoreFilters">
          {{ showMoreFilters ? '收起筛选' : extraFilterItems.length ? `更多筛选 (${extraFilterItems.length})` : '更多筛选' }}
        </el-button>
      </div>
      <div v-show="showMoreFilters" class="toolbar toolbar-more">
        <el-select v-model="categoryFilter" placeholder="分类" clearable style="width: 140px">
          <el-option v-for="c in meta.categories" :key="c.value" :label="c.label" :value="c.value" />
        </el-select>
        <el-select v-model="activeFilter" placeholder="状态" clearable style="width: 110px">
          <el-option label="启用" value="true" />
          <el-option label="停用" value="false" />
        </el-select>
      </div>
      <ActiveFilterHint
        :visible="!showMoreFilters"
        :items="extraFilterItems"
        @remove="clearExtraFilter"
        @clear="clearExtraFilters"
      />

      <el-table v-loading="loading" :data="items" stripe>
        <el-table-column prop="id" label="ID" width="70" />
        <el-table-column prop="name" label="名称" min-width="140" />
        <el-table-column prop="code" label="Code" width="150" />
        <el-table-column prop="category_label" label="分类" width="120" />
        <el-table-column prop="model_family_label" label="模型族" width="110" />
        <el-table-column label="状态" width="80">
          <template #default="{ row }">
            <el-tag :type="row.is_active ? 'success' : 'info'" size="small">{{ row.is_active ? '启用' : '停用' }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column prop="updated_at" label="更新时间" width="170">
          <template #default="{ row }">{{ formatDate(row.updated_at) }}</template>
        </el-table-column>
        <el-table-column label="操作" width="220" fixed="right">
          <template #default="{ row }">
            <div class="op-btns">
              <el-button link type="primary" size="small" @click="openDetail(row)">查看</el-button>
              <el-button v-if="userStore.hasPermission('prompt_template:edit')" link type="primary" size="small" @click="openEdit(row)">编辑</el-button>
              <el-popconfirm
                v-if="userStore.hasPermission('prompt_template:delete')"
                title="确定删除该模板吗？"
                @confirm="confirmDelete(row.id)"
              >
                <template #reference>
                  <el-button link type="danger" size="small">删除</el-button>
                </template>
              </el-popconfirm>
            </div>
          </template>
        </el-table-column>
      </el-table>
    </el-card>

    <el-dialog v-model="showForm" :title="formMode === 'create' ? '新建提示词模板' : '编辑提示词模板'" width="640px" @close="resetForm">
      <el-form ref="formRef" :model="form" :rules="formRules" label-width="100px">
        <el-row :gutter="16">
          <el-col :span="12">
            <el-form-item label="Code" prop="code">
              <el-input v-model="form.code" placeholder="如 general_chat" :disabled="formMode === 'edit'" />
            </el-form-item>
          </el-col>
          <el-col :span="12">
            <el-form-item label="名称" prop="name">
              <el-input v-model="form.name" placeholder="展示名称" />
            </el-form-item>
          </el-col>
        </el-row>
        <el-row :gutter="16">
          <el-col :span="12">
            <el-form-item label="分类" prop="category">
              <el-select v-model="form.category" style="width: 100%">
                <el-option v-for="c in meta.categories" :key="c.value" :label="c.label" :value="c.value" />
              </el-select>
            </el-form-item>
          </el-col>
          <el-col :span="12">
            <el-form-item label="模型族">
              <el-select v-model="form.model_family" style="width: 100%">
                <el-option v-for="f in meta.model_families" :key="f.value" :label="f.label" :value="f.value" />
              </el-select>
            </el-form-item>
          </el-col>
        </el-row>
        <el-form-item label="描述">
          <el-input v-model="form.description" type="textarea" :rows="2" />
        </el-form-item>
        <el-form-item label="提示词" prop="system_prompt">
          <el-input
            v-model="form.system_prompt"
            type="textarea"
            :rows="8"
            placeholder="System 角色设定与行为约束；用户实际输入在推理时由调用方传入"
          />
        </el-form-item>
        <el-form-item label="状态">
          <el-switch v-model="form.is_active" active-text="启用" inactive-text="停用" />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="showForm = false">取消</el-button>
        <el-button type="primary" plain @click="previewForm">预览</el-button>
        <el-button type="primary" :loading="submitting" @click="submitForm">保存</el-button>
      </template>
    </el-dialog>

    <el-dialog v-model="showDetail" title="提示词模板详情" width="600px">
      <template v-if="detail">
        <el-descriptions :column="2" border>
          <el-descriptions-item label="ID">{{ detail.id }}</el-descriptions-item>
          <el-descriptions-item label="Code">{{ detail.code }}</el-descriptions-item>
          <el-descriptions-item label="名称">{{ detail.name }}</el-descriptions-item>
          <el-descriptions-item label="分类">{{ detail.category_label }}</el-descriptions-item>
          <el-descriptions-item label="模型族">{{ detail.model_family_label }}</el-descriptions-item>
          <el-descriptions-item label="状态">
            <el-tag :type="detail.is_active ? 'success' : 'info'" size="small">{{ detail.is_active ? '启用' : '停用' }}</el-tag>
          </el-descriptions-item>
          <el-descriptions-item label="描述" :span="2">{{ detail.description || '-' }}</el-descriptions-item>
        </el-descriptions>
        <div class="detail-block">
          <h4>提示词（System）</h4>
          <pre class="prompt-block">{{ detail.system_prompt || '（无）' }}</pre>
        </div>
      </template>
    </el-dialog>

    <el-dialog v-model="showPreview" title="提示词预览" width="560px">
      <p class="preview-hint">以下为部署时注入的 System 提示词；用户消息由推理调用方在运行时传入。</p>
      <pre v-if="previewResult" class="prompt-block">{{ previewResult.system_prompt || '（无）' }}</pre>
    </el-dialog>
  </div>
</template>

<script setup>
import { ref, reactive, computed, onMounted, watch } from 'vue'
import { ElMessage } from 'element-plus'
import { Plus } from '@element-plus/icons-vue'
import { useUserStore } from '@/stores/user'
import { promptTemplatesApi } from '@/api'
import ActiveFilterHint from '@/components/ActiveFilterHint.vue'

const userStore = useUserStore()
const loading = ref(false)
const items = ref([])
const search = ref('')
const categoryFilter = ref('')
const activeFilter = ref('')
const showMoreFilters = ref(false)
const listReady = ref(false)
let searchTimer = null
const meta = ref({ categories: [], model_families: [] })

const extraFilterItems = computed(() => {
  const items = []
  if (categoryFilter.value) {
    const cat = (meta.value.categories || []).find((c) => c.value === categoryFilter.value)
    items.push({ key: 'category', label: '分类', text: cat?.label || categoryFilter.value })
  }
  if (activeFilter.value !== '') {
    items.push({ key: 'active', label: '状态', text: activeFilter.value === 'true' ? '启用' : '停用' })
  }
  return items
})

function clearExtraFilter(key) {
  if (key === 'category') categoryFilter.value = ''
  else if (key === 'active') activeFilter.value = ''
}

function clearExtraFilters() {
  categoryFilter.value = ''
  activeFilter.value = ''
}

const showForm = ref(false)
const formRef = ref()
const formMode = ref('create')
const editId = ref(null)
const submitting = ref(false)
const form = reactive({
  code: '',
  name: '',
  category: 'chat',
  description: '',
  system_prompt: '',
  model_family: 'general',
  is_active: true,
})
const formRules = {
  code: [{ required: true, message: '请输入 Code', trigger: 'blur' }],
  name: [{ required: true, message: '请输入名称', trigger: 'blur' }],
  system_prompt: [{ required: true, message: '请输入提示词', trigger: 'blur' }],
}

const showDetail = ref(false)
const detail = ref(null)
const showPreview = ref(false)
const previewResult = ref(null)

function formatDate(s) {
  if (!s) return '-'
  return new Date(s).toLocaleString('zh-CN')
}

async function loadMeta() {
  try {
    meta.value = await promptTemplatesApi.meta()
  } catch {
    meta.value = { categories: [], model_families: [] }
  }
}

async function loadData() {
  loading.value = true
  try {
    const res = await promptTemplatesApi.list({
      search: search.value,
      category: categoryFilter.value,
      is_active: activeFilter.value,
    })
    items.value = res.items || []
  } finally {
    loading.value = false
  }
}

function resetForm() {
  editId.value = null
  Object.assign(form, {
    code: '',
    name: '',
    category: 'chat',
    description: '',
    system_prompt: '',
    model_family: 'general',
    is_active: true,
  })
}

function openCreate() {
  formMode.value = 'create'
  resetForm()
  showForm.value = true
}

function openEdit(row) {
  formMode.value = 'edit'
  editId.value = row.id
  Object.assign(form, {
    code: row.code,
    name: row.name,
    category: row.category,
    description: row.description || '',
    system_prompt: row.system_prompt || '',
    model_family: row.model_family || 'general',
    is_active: row.is_active !== false,
  })
  showForm.value = true
}

async function submitForm() {
  await formRef.value.validate()
  submitting.value = true
  try {
    if (formMode.value === 'create') {
      await promptTemplatesApi.create({ ...form })
      ElMessage.success('创建成功')
    } else {
      await promptTemplatesApi.update(editId.value, { ...form })
      ElMessage.success('更新成功')
    }
    showForm.value = false
    loadData()
  } catch (e) {
    ElMessage.error(e?.response?.data?.detail || e?.message || '保存失败')
  } finally {
    submitting.value = false
  }
}

async function openDetail(row) {
  detail.value = await promptTemplatesApi.get(row.id)
  showDetail.value = true
}

async function confirmDelete(id) {
  try {
    await promptTemplatesApi.delete(id)
    ElMessage.success('删除成功')
    loadData()
  } catch (e) {
    ElMessage.error(e?.response?.data?.detail || '删除失败')
  }
}

function previewForm() {
  previewResult.value = { system_prompt: form.system_prompt }
  showPreview.value = true
}

onMounted(async () => {
  await loadMeta()
  await loadData()
  listReady.value = true
})

watch(
  () => [categoryFilter.value, activeFilter.value],
  () => {
    if (!listReady.value) return
    loadData()
  }
)
watch(search, () => {
  if (!listReady.value) return
  clearTimeout(searchTimer)
  searchTimer = setTimeout(() => loadData(), 300)
})
</script>

<style scoped>
.page-header { display: flex; align-items: center; justify-content: space-between; gap: 16px; margin-bottom: 16px; flex-wrap: wrap; }
.page-desc { margin: 0; color: var(--el-text-color-secondary); font-size: 13px; }
.detail-block { margin-top: 16px; }
.detail-block h4 { margin: 0 0 8px; font-size: 14px; color: var(--el-text-color-secondary); }
.prompt-block {
  margin: 0;
  padding: 12px;
  background: var(--el-fill-color-light);
  border-radius: 6px;
  white-space: pre-wrap;
  word-break: break-word;
  font-size: 13px;
  line-height: 1.6;
}
.preview-hint { margin: 0 0 12px; font-size: 13px; color: var(--el-text-color-secondary); }
</style>

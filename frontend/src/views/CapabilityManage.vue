<template>
  <div class="capability-page">
    <div class="page-header" style="justify-content: space-between">
      <p class="page-desc">多层级模型能力映射（Taxonomy），用于调度时按能力检索模型</p>
      <el-button v-if="userStore.hasPermission('capability:create')" type="primary" @click="openCreate">
        <el-icon><Plus /></el-icon>
        添加能力
      </el-button>
    </div>
    <el-card>
      <div class="toolbar">
        <el-input v-model="search" placeholder="搜索 Code、名称或描述" clearable style="width: 240px" />
      </div>
      <el-table v-loading="loading" :data="filteredItems" stripe>
        <el-table-column prop="id" label="ID" width="80" />
        <el-table-column prop="code" label="Code" width="160" />
        <el-table-column prop="name" label="名称" width="140" />
        <el-table-column prop="description" label="描述" min-width="200" show-overflow-tooltip />
        <el-table-column prop="sort_order" label="排序" width="80" />
        <el-table-column label="操作" width="200" fixed="right">
          <template #default="{ row }">
            <div class="op-btns">
              <el-button link type="primary" size="small" @click="openDetail(row)">查看</el-button>
              <el-button v-if="userStore.hasPermission('capability:edit')" link type="primary" size="small" @click="openEdit(row)">编辑</el-button>
              <el-popconfirm
                v-if="userStore.hasPermission('capability:delete')"
                title="确定删除该能力吗？"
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

    <el-dialog v-model="showForm" :title="formMode === 'create' ? '添加能力' : '编辑能力'" width="480px" @close="resetForm">
      <el-form ref="formRef" :model="form" :rules="formRules" label-width="90px">
        <el-form-item label="Code" prop="code">
          <el-input v-model="form.code" placeholder="如 semantic_parsing" :disabled="formMode === 'edit'" />
        </el-form-item>
        <el-form-item label="名称" prop="name">
          <el-input v-model="form.name" placeholder="如 语义解析" />
        </el-form-item>
        <el-form-item label="描述" prop="description">
          <el-input v-model="form.description" type="textarea" rows="2" />
        </el-form-item>
        <el-form-item label="排序" prop="sort_order">
          <el-input-number v-model="form.sort_order" :min="0" />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="showForm = false">取消</el-button>
        <el-button type="primary" :loading="submitting" @click="submitForm">确定</el-button>
      </template>
    </el-dialog>

    <el-dialog v-model="showDetail" title="能力详情" width="480px">
      <el-descriptions v-if="detail" :column="1" border>
        <el-descriptions-item label="ID">{{ detail.id }}</el-descriptions-item>
        <el-descriptions-item label="Code">{{ detail.code }}</el-descriptions-item>
        <el-descriptions-item label="名称">{{ detail.name }}</el-descriptions-item>
        <el-descriptions-item label="描述">{{ detail.description || '-' }}</el-descriptions-item>
        <el-descriptions-item label="排序">{{ detail.sort_order }}</el-descriptions-item>
      </el-descriptions>
    </el-dialog>
  </div>
</template>

<script setup>
import { ref, reactive, onMounted, computed } from 'vue'
import { ElMessage } from 'element-plus'
import { Plus } from '@element-plus/icons-vue'
import { useUserStore } from '@/stores/user'
import { capabilitiesApi } from '@/api'

const userStore = useUserStore()
const loading = ref(false)
const items = ref([])
const search = ref('')
const filteredItems = computed(() => {
  const q = (search.value || '').trim().toLowerCase()
  if (!q) return items.value
  return items.value.filter((row) =>
    [row.code, row.name, row.description].some((v) => String(v || '').toLowerCase().includes(q))
  )
})
const showForm = ref(false)
const formRef = ref()
const formMode = ref('create')
const form = reactive({ code: '', name: '', description: '', sort_order: 0 })
const formRules = { code: [{ required: true, message: '请输入 code', trigger: 'blur' }], name: [{ required: true, message: '请输入名称', trigger: 'blur' }] }
const editId = ref(null)
const submitting = ref(false)
const showDetail = ref(false)
const detail = ref(null)

async function loadData() {
  loading.value = true
  try {
    items.value = await capabilitiesApi.list()
  } finally {
    loading.value = false
  }
}

function openCreate() {
  formMode.value = 'create'
  resetForm()
  showForm.value = true
}

function openEdit(row) {
  formMode.value = 'edit'
  editId.value = row.id
  form.code = row.code
  form.name = row.name
  form.description = row.description || ''
  form.sort_order = row.sort_order ?? 0
  showForm.value = true
}

function resetForm() {
  editId.value = null
  form.code = ''
  form.name = ''
  form.description = ''
  form.sort_order = 0
}

async function submitForm() {
  await formRef.value.validate()
  submitting.value = true
  try {
    if (formMode.value === 'create') {
      await capabilitiesApi.create(form)
      ElMessage.success('添加成功')
    } else {
      await capabilitiesApi.update(editId.value, form)
      ElMessage.success('更新成功')
    }
    showForm.value = false
    loadData()
  } finally {
    submitting.value = false
  }
}

async function openDetail(row) {
  detail.value = await capabilitiesApi.get(row.id)
  showDetail.value = true
}

async function confirmDelete(id) {
  await capabilitiesApi.delete(id)
  ElMessage.success('删除成功')
  loadData()
}

onMounted(loadData)
</script>

<style scoped>
.page-header { display: flex; align-items: center; gap: 16px; margin-bottom: 16px; flex-wrap: wrap; }
.page-title { margin: 0; font-size: 18px; }
.page-desc { margin: 0; color: var(--el-text-color-secondary); font-size: 13px; }
</style>

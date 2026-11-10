<template>
  <div class="schedule-page">
    <div class="page-header">
      <p class="page-desc">按实时可用状态和请求并发选择模型，提供统一推理入口、故障切换与调用记录。</p>
    </div>

    <el-tabs v-model="activeTab">
      <el-tab-pane label="统一推理" name="inference">
        <el-card>
          <el-alert title="只向已加载且可访问的模型转发。无匹配模型返回 503，并发已满返回 429；不会自动挤占训练 GPU 或部署模型。" type="info" show-icon />
          <el-form label-width="110px" class="result-table">
            <el-form-item label="选择策略"><el-select v-model="inferenceStrategy">
              <el-option label="最少并发" value="least_busy" /><el-option label="轮询" value="round_robin" /><el-option label="固定顺序（模型 ID）" value="priority" />
            </el-select></el-form-item>
            <el-form-item label="所需能力"><el-select v-model="inferenceCapability" clearable placeholder="不限"><el-option v-for="c in capabilityOptions" :key="c.code" :label="c.name" :value="c.code" /></el-select></el-form-item>
            <el-form-item label="业务场景"><el-select v-model="inferenceScenario" clearable placeholder="不限"><el-option v-for="s in scenarioOptions" :key="s.code" :label="s.name" :value="s.code" /></el-select></el-form-item>
            <el-form-item label="关键词规则"><el-switch v-model="inferenceRules" /><span class="form-hint">启用后按规则限定候选池；规则中的模型列表用作候选，不顺序串接回答。</span></el-form-item>
            <el-form-item label="输入问题"><el-input v-model="inferenceText" type="textarea" :rows="4" maxlength="16000" /></el-form-item>
            <el-form-item v-if="userStore.hasPermission('model:inference')" label="图片">
              <label class="form-hint">可选，PNG / JPEG / WebP，最大 5 MiB
                <input type="file" accept="image/png,image/jpeg,image/webp" :disabled="inferenceLoading" @change="selectInferenceImage" />
              </label>
              <div v-if="inferenceImage" class="image-preview">
                <img :src="inferenceImage" :alt="inferenceImageName" />
                <el-button link :disabled="inferenceLoading" @click="clearInferenceImage">移除图片</el-button>
              </div>
              <div class="form-hint">带图时只转发已加载的视觉模型；纯文本可走任意已加载模型。</div>
            </el-form-item>
            <el-form-item><el-button v-if="userStore.hasPermission('schedule:view') && userStore.hasPermission('model:inference')" type="primary" :loading="inferenceLoading" @click="runInference">调用模型</el-button></el-form-item>
          </el-form>
          <div v-if="inferenceResult">
            <el-descriptions :column="2" border><el-descriptions-item label="实际模型">{{ inferenceResult.routing?.model_uid }}</el-descriptions-item><el-descriptions-item label="尝试次数">{{ inferenceResult.routing?.attempts }}</el-descriptions-item></el-descriptions>
            <pre class="answer-text">{{ inferenceResult.choices?.[0]?.message?.content }}</pre>
          </div>
        </el-card>
      </el-tab-pane>
      <el-tab-pane label="调用记录" name="history">
        <el-card>
          <template #header>
            <span>最近调用（不保存问题或回答正文）</span>
            <el-button v-if="userStore.hasPermission('schedule:view')" link @click="loadRequests">刷新</el-button>
          </template>
          <p class="form-hint">每条记录代表一次模型尝试，失败切换可能产生相同请求 ID 的多条记录。调用时间按浏览器所在时区显示；公共 API / 系统调用无法对应到具体登录用户。</p>
          <el-table v-loading="historyLoading" :data="requestHistory">
            <el-table-column prop="caller" label="调用者" min-width="160" show-overflow-tooltip />
            <el-table-column label="调用时间" width="190"><template #default="{ row }">{{ formatCallTime(row.created_at) }}</template></el-table-column>
            <el-table-column prop="model_uid" label="实际模型" min-width="180" />
            <el-table-column prop="status" label="结果" width="130" />
            <el-table-column prop="latency_ms" label="耗时 ms" width="130" />
            <el-table-column prop="request_id" label="请求 ID" min-width="160" />
          </el-table>
          <el-pagination v-model:current-page="historyPage" v-model:page-size="historyPageSize" :total="historyTotal" :page-sizes="[10, 20, 50, 100]" layout="total, sizes, prev, pager, next, jumper" class="result-table" @current-change="loadRequests" @size-change="resetHistory" />
        </el-card>
      </el-tab-pane>
      <!-- 能力调度 -->
      <el-tab-pane label="能力调度" name="schedule">
        <el-card>
          <div class="filter-row">
            <el-select v-model="scheduleForm.capability" placeholder="能力(code)" clearable filterable style="width: 180px">
              <el-option v-for="c in capabilityOptions" :key="c.code" :label="c.name" :value="c.code" />
            </el-select>
            <el-select v-model="scheduleForm.scenario" placeholder="场景(code)" clearable filterable style="width: 180px">
              <el-option v-for="s in scenarioOptions" :key="s.code" :label="s.name" :value="s.code" />
            </el-select>
            <el-select v-model="scheduleForm.source" style="width: 120px">
              <el-option label="全部" value="both" />
              <el-option label="仅基础模型" value="base" />
              <el-option label="仅微调模型" value="finetuned" />
            </el-select>
            <el-input-number v-model="scheduleForm.max_vram_gb" placeholder="最大显存GB" :min="0" clearable style="width: 140px" />
            <el-button v-if="userStore.hasPermission('schedule:view')" type="primary" :loading="scheduleLoading" @click="runSchedule">调度</el-button>
          </div>
          <div v-if="gpuLoad != null" class="gpu-load">
            <template v-if="gpuLoad.available">
              <span v-for="(load, vendor) in gpuLoad.vendors" :key="vendor" class="gpu-vendor-load">
                {{ vendor === 'ascend' ? '昇腾 NPU' : 'NVIDIA GPU' }} {{ load.gpu_count }} 张 ·
                <strong>{{ load.avg_utilization == null ? '利用率未知' : `${load.avg_utilization}%` }}</strong>
              </span>
            </template><span v-else>GPU / NPU 监控暂不可用</span>
          </div>
          <el-table v-if="scheduleResult" :data="scheduleResult.candidates" stripe class="result-table">
            <el-table-column prop="model_type" label="类型" width="100">
              <template #default="{ row }">{{ row.model_type === 'base' ? '基础模型' : '微调模型' }}</template>
            </el-table-column>
            <el-table-column prop="name" label="名称" min-width="160" />
            <el-table-column prop="version" label="版本" width="90" />
            <el-table-column prop="vram_gb" label="显存(GB)" width="100" />
            <el-table-column prop="inflight" label="当前并发" width="100" /><el-table-column prop="latency_ms" label="平均耗时 ms" width="120" /><el-table-column prop="health" label="服务状态" width="120" /><el-table-column label="熔断" width="90"><template #default="{ row }">{{ row.circuit_open ? '冷却中' : '正常' }}</template></el-table-column>
            <el-table-column prop="deployed" label="已部署" width="90">
              <template #default="{ row }">{{ row.deployed ? '是' : '否' }}</template>
            </el-table-column>
            <el-table-column prop="capability_tags" label="能力标签">
              <template #default="{ row }">{{ (row.capability_tags && row.capability_tags.length) ? row.capability_tags.join(', ') : '-' }}</template>
            </el-table-column>
            <el-table-column prop="scenario_tags" label="场景标签">
              <template #default="{ row }">{{ (row.scenario_tags && row.scenario_tags.length) ? row.scenario_tags.join(', ') : '-' }}</template>
            </el-table-column>
          </el-table>
          <div v-else-if="!scheduleLoading && !scheduleResult" class="tip">选择能力/场景后点击「调度」获取推荐模型列表</div>
        </el-card>
      </el-tab-pane>

      <!-- 关键词路由 -->
      <el-tab-pane label="关键词路由" name="route">
        <el-card>
          <el-form label-width="90px">
            <el-form-item label="输入文本">
              <el-input v-model="routeText" type="textarea" :rows="4" placeholder="输入用户问题或业务文本，如：电报 ACFT 故障 更换" />
            </el-form-item>
            <el-form-item>
              <el-button type="primary" :loading="routeLoading" @click="runRoute">路由</el-button>
            </el-form-item>
          </el-form>
          <el-descriptions v-if="routeResult" :column="1" border class="route-result">
            <el-descriptions-item label="是否命中规则">{{ routeResult.matched ? '是' : '否' }}</el-descriptions-item>
            <el-descriptions-item v-if="routeResult.matched" label="规则名称">{{ routeResult.rule_name }}</el-descriptions-item>
            <el-descriptions-item label="建议场景">{{ routeResult.scenario_code || '-' }}</el-descriptions-item>
            <el-descriptions-item label="建议能力">{{ routeResult.capability_code || '-' }}</el-descriptions-item>
            <el-descriptions-item label="模型链">
              <template v-if="!routeResult.model_chain || !routeResult.model_chain.length">
                <span v-if="routeResult.scenario_code || routeResult.capability_code" class="model-chain-hint">
                  未配置模型链，可前往「能力调度」按上述场景与能力获取推荐模型
                </span>
                <span v-else>-</span>
              </template>
              <span v-else>{{ routeResult.model_chain.map(m => `${m.model_type}:${m.id}`).join(' → ') }}</span>
            </el-descriptions-item>
          </el-descriptions>
          <div v-else-if="!routeLoading && !routeResult" class="tip">输入文本后点击「路由」获取建议场景、能力与模型链</div>
        </el-card>
        <el-card v-if="userStore.hasPermission('capability:list')" class="rules-card">
          <template #header>
            <span>关键词路由规则</span>
            <el-button v-if="userStore.hasPermission('capability:create')" type="primary" size="small" @click="openRuleForm()">添加规则</el-button>
          </template>
          <el-table :data="routeRules" stripe size="small">
            <el-table-column prop="name" label="名称" width="140" />
            <el-table-column prop="keyword_pattern" label="关键词" min-width="200" show-overflow-tooltip />
            <el-table-column prop="scenario_code" label="场景" width="120" />
            <el-table-column prop="capability_code" label="能力" width="120" />
            <el-table-column prop="sort_order" label="排序" width="80" />
            <el-table-column v-if="userStore.hasPermission('capability:edit') || userStore.hasPermission('capability:delete')" label="操作" width="140" fixed="right">
              <template #default="{ row }">
                <div class="op-btns">
                  <el-button v-if="userStore.hasPermission('capability:edit')" link type="primary" size="small" @click="openRuleForm(row)">编辑</el-button>
                  <el-popconfirm
                    v-if="userStore.hasPermission('capability:delete')"
                    title="确定删除该规则吗？"
                    @confirm="deleteRule(row.id)"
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
      </el-tab-pane>
      <el-tab-pane label="公共 API" name="public-api">
        <el-card>
          <p>供外部脚本或服务调用。请使用<strong>个人中心</strong>的推理 API Key。完整 OpenAPI 说明见 <router-link to="/api-docs">接口文档</router-link>。</p>
          <p>请求地址：<code>{{ publicApiUrl }}</code></p>
          <p>将 YOUR_API_KEY 替换为个人推理 Key 后在终端运行：</p>
          <pre class="api-example">{{ publicApiExample }}</pre>
          <p class="form-hint">model=auto 自动选择已加载模型；strategy 可选 least_busy、round_robin 或 priority。使用个人 Key 时调用记录对应到该用户。401 密钥无效，429 并发已满，503 无可用模型。</p>
        </el-card>
      </el-tab-pane>
    </el-tabs>

    <!-- 规则新增/编辑弹窗 -->
    <el-dialog v-model="showRuleForm" :title="ruleFormId ? '编辑规则' : '添加规则'" width="560px" @close="resetRuleForm">
      <el-form ref="ruleFormRef" :model="ruleForm" label-width="100px">
        <el-form-item label="规则名称" prop="name">
          <el-input v-model="ruleForm.name" placeholder="如：电报类输入" />
        </el-form-item>
        <el-form-item label="关键词" prop="keyword_pattern">
          <el-input v-model="ruleForm.keyword_pattern" placeholder="多个关键词用英文逗号分隔，命中任一即匹配" />
        </el-form-item>
        <el-form-item label="建议场景" prop="scenario_code">
          <el-select v-model="ruleForm.scenario_code" placeholder="可选" clearable filterable style="width: 100%">
            <el-option v-for="s in scenarioOptions" :key="s.code" :label="s.name" :value="s.code" />
          </el-select>
        </el-form-item>
        <el-form-item label="建议能力" prop="capability_code">
          <el-select v-model="ruleForm.capability_code" placeholder="可选" clearable filterable style="width: 100%">
            <el-option v-for="c in capabilityOptions" :key="c.code" :label="c.name" :value="c.code" />
          </el-select>
        </el-form-item>
        <el-form-item label="模型链">
          <div class="model-chain-editor">
            <div v-for="(step, idx) in ruleForm.model_chain" :key="idx" class="chain-row">
              <el-select v-model="step.value" placeholder="选择模型" filterable style="flex:1">
                <el-option-group v-for="grp in modelChainOptions" :key="grp.label" :label="grp.label">
                  <el-option v-for="opt in grp.options" :key="opt.key" :label="opt.label" :value="opt.key" />
                </el-option-group>
              </el-select>
              <el-button link type="danger" size="small" @click="ruleForm.model_chain.splice(idx, 1)">移除</el-button>
            </div>
            <el-button type="primary" plain size="small" @click="addChainStep">添加一步</el-button>
          </div>
          <div class="form-hint">按顺序添加模型，路由命中后将按此链推荐；不配置则仅返回场景与能力</div>
        </el-form-item>
        <el-form-item label="排序" prop="sort_order">
          <el-input-number v-model="ruleForm.sort_order" :min="0" />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="showRuleForm = false">取消</el-button>
        <el-button type="primary" :loading="ruleSubmitting" @click="submitRuleForm">确定</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup>
import { ref, reactive, onMounted } from 'vue'
import { ElMessage } from 'element-plus'
import { useUserStore } from '@/stores/user'
import { scheduleApi, semanticRouteApi, capabilitiesApi, scenariosApi, baseModelsApi, modelsApi } from '@/api'

const userStore = useUserStore()
const activeTab = ref('inference')
const inferenceText = ref('')
const inferenceImage = ref('')
const inferenceImageName = ref('')
const inferenceStrategy = ref('least_busy')
const inferenceRules = ref(false)
const inferenceCapability = ref('')
const inferenceScenario = ref('')
const inferenceLoading = ref(false)
const inferenceResult = ref(null)
const requestHistory = ref([])
const historyPage = ref(1)
const historyPageSize = ref(20)
const historyTotal = ref(0)
const historyLoading = ref(false)
let historyRequestVersion = 0
const publicApiUrl = `${window.location.origin}/inference/v1/chat/completions`
const publicApiExample = `curl '${publicApiUrl}' \\
  -H 'Authorization: Bearer YOUR_API_KEY' \\
  -H 'Content-Type: application/json' \\
  -d '{"model":"auto","strategy":"least_busy","messages":[{"role":"user","content":"你好"}],"max_tokens":256,"stream":false}'`
function formatCallTime(timestamp) {
  if (timestamp == null) return '-'
  return new Date(timestamp * 1000).toLocaleString('zh-CN', { hour12: false })
}
function resetHistory() {
  historyPage.value = 1
  return loadRequests()
}
function clearInferenceImage() {
  inferenceImage.value = ''
  inferenceImageName.value = ''
}
async function selectInferenceImage(event) {
  const file = event.target.files?.[0]
  event.target.value = ''
  if (!file) return
  if (!['image/png', 'image/jpeg', 'image/webp'].includes(file.type) || file.size > 5 * 1024 * 1024) {
    ElMessage.warning('请选择不超过 5 MiB 的 PNG、JPEG 或 WebP 图片')
    return
  }
  try {
    const data = await new Promise((resolve, reject) => {
      const reader = new FileReader()
      reader.onload = () => resolve(reader.result)
      reader.onerror = reject
      reader.readAsDataURL(file)
    })
    inferenceImage.value = String(data)
    inferenceImageName.value = file.name
  } catch {
    ElMessage.error('图片读取失败')
  }
}
async function loadRequests() {
  const version = ++historyRequestVersion
  historyLoading.value = true
  try {
    const result = await scheduleApi.requests({ page: historyPage.value, limit: historyPageSize.value })
    if (version !== historyRequestVersion) return
    historyTotal.value = result.total || 0
    const lastPage = Math.max(1, Math.ceil(historyTotal.value / historyPageSize.value))
    if (historyPage.value > lastPage) {
      historyPage.value = lastPage
      return loadRequests()
    }
    requestHistory.value = result.items || []
  } catch {
    if (version === historyRequestVersion) ElMessage.error('调用记录加载失败，请重试')
  } finally {
    if (version === historyRequestVersion) historyLoading.value = false
  }
}
async function runInference() {
  if (!inferenceText.value.trim()) return ElMessage.warning('请输入问题')
  inferenceLoading.value = true
  inferenceResult.value = null
  try {
    const content = inferenceImage.value
      ? [
          { type: 'image_url', image_url: { url: inferenceImage.value } },
          { type: 'text', text: inferenceText.value.trim() },
        ]
      : inferenceText.value.trim()
    inferenceResult.value = await scheduleApi.chat({
      model: 'auto',
      messages: [{ role: 'user', content }],
      capabilities: inferenceCapability.value ? [inferenceCapability.value] : [],
      scenarios: inferenceScenario.value ? [inferenceScenario.value] : [],
      strategy: inferenceStrategy.value,
      use_rules: inferenceRules.value,
    })
  } catch (e) { ElMessage.error(e?.response?.data?.detail || e?.response?.data?.message || '调度调用失败') }
  finally { inferenceLoading.value = false; await resetHistory() }
}
const capabilityOptions = ref([])
const scenarioOptions = ref([])
const scheduleForm = reactive({
  capability: '',
  scenario: '',
  source: 'both',
  max_vram_gb: null
})
const scheduleLoading = ref(false)
const scheduleResult = ref(null)
const gpuLoad = ref(null)

const routeText = ref('')
const routeLoading = ref(false)
const routeResult = ref(null)
const routeRules = ref([])
const showRuleForm = ref(false)
const ruleFormId = ref(null)
const ruleFormRef = ref()
const ruleForm = ref({
  name: '',
  keyword_pattern: '',
  scenario_code: '',
  capability_code: '',
  model_chain: [],  // 内部为 { value: 'base:1', model_type, id }，提交时转为 [{ model_type, id }]
  sort_order: 0
})
const ruleSubmitting = ref(false)
const baseModelOptions = ref([])
const finetunedModelOptions = ref([])
const modelChainOptions = ref([{ label: '基础模型', options: [] }, { label: '微调模型', options: [] }])

async function loadOptions() {
  try {
    capabilityOptions.value = await capabilitiesApi.listOptions() || []
  } catch { capabilityOptions.value = [] }
  try {
    scenarioOptions.value = await scenariosApi.listOptions() || []
  } catch { scenarioOptions.value = [] }
}

async function loadGpuLoad() {
  try {
    gpuLoad.value = await scheduleApi.getGpuLoad()
  } catch {
    gpuLoad.value = { avg_utilization: 0, gpu_count: 0 }
  }
}

async function runSchedule() {
  scheduleLoading.value = true
  scheduleResult.value = null
  try {
    const params = {
      source: scheduleForm.source,
      top_k: 10
    }
    if (scheduleForm.capability) params.capability = scheduleForm.capability
    if (scheduleForm.scenario) params.scenario = scheduleForm.scenario
    if (scheduleForm.max_vram_gb != null && scheduleForm.max_vram_gb > 0) params.max_vram_gb = scheduleForm.max_vram_gb
    scheduleResult.value = await scheduleApi.schedule(params)
    gpuLoad.value = scheduleResult.value.gpu_load || gpuLoad.value
  } catch (e) {
    ElMessage.error(e?.response?.data?.detail || e?.message || '调度失败')
  } finally {
    scheduleLoading.value = false
  }
}

async function runRoute() {
  if (!routeText.value.trim()) {
    ElMessage.warning('请输入文本')
    return
  }
  routeLoading.value = true
  routeResult.value = null
  try {
    routeResult.value = await semanticRouteApi.routeByBody({ text: routeText.value.trim(), input_type: 'text' })
  } catch (e) {
    ElMessage.error(e?.response?.data?.detail || e?.message || '路由失败')
  } finally {
    routeLoading.value = false
  }
}

async function loadRouteRules() {
  try {
    const res = await semanticRouteApi.listRules()
    routeRules.value = res.items || []
  } catch {
    routeRules.value = []
  }
}

function buildModelChainOptions() {
  const base = (baseModelOptions.value || []).map((m) => ({ key: `base:${m.id}`, label: m.name, model_type: 'base', id: m.id }))
  const finetuned = (finetunedModelOptions.value || []).map((m) => ({ key: `finetuned:${m.id}`, label: m.name, model_type: 'finetuned', id: m.id }))
  modelChainOptions.value = [
    { label: '基础模型', options: base },
    { label: '微调模型', options: finetuned }
  ]
}

function openRuleForm(row) {
  ruleFormId.value = row ? row.id : null
  ruleForm.value = {
    name: row ? row.name : '',
    keyword_pattern: row ? row.keyword_pattern : '',
    scenario_code: row ? row.scenario_code : '',
    capability_code: row ? row.capability_code : '',
    model_chain: (row && row.model_chain && Array.isArray(row.model_chain))
      ? row.model_chain.map((m) => ({ value: `${m.model_type}:${m.id}`, model_type: m.model_type, id: m.id }))
      : [],
    sort_order: row ? row.sort_order : 0
  }
  buildModelChainOptions()
  showRuleForm.value = true
}

function resetRuleForm() {
  ruleFormId.value = null
  ruleForm.value = { name: '', keyword_pattern: '', scenario_code: '', capability_code: '', model_chain: [], sort_order: 0 }
}

function addChainStep() {
  ruleForm.value.model_chain.push({ value: '', model_type: 'base', id: null })
}

async function submitRuleForm() {
  if (!ruleForm.value.name || !ruleForm.value.keyword_pattern) {
    ElMessage.warning('请填写规则名称和关键词')
    return
  }
  const payload = {
    name: ruleForm.value.name,
    keyword_pattern: ruleForm.value.keyword_pattern,
    scenario_code: ruleForm.value.scenario_code || '',
    capability_code: ruleForm.value.capability_code || '',
    model_chain: ruleForm.value.model_chain
      .filter((s) => s.value && s.value.includes(':'))
      .map((s) => {
        const [model_type, idStr] = s.value.split(':')
        return { model_type, id: parseInt(idStr, 10) }
      }),
    sort_order: ruleForm.value.sort_order
  }
  ruleSubmitting.value = true
  try {
    if (ruleFormId.value) {
      await semanticRouteApi.updateRule(ruleFormId.value, payload)
      ElMessage.success('规则已更新')
    } else {
      await semanticRouteApi.createRule(payload)
      ElMessage.success('规则已添加')
    }
    showRuleForm.value = false
    loadRouteRules()
  } catch (e) {
    ElMessage.error(e?.response?.data?.detail || e?.message || '保存失败')
  } finally {
    ruleSubmitting.value = false
  }
}

async function deleteRule(id) {
  try {
    await semanticRouteApi.deleteRule(id)
    ElMessage.success('已删除')
    loadRouteRules()
  } catch (e) {
    ElMessage.error(e?.response?.data?.detail || e?.message || '删除失败')
  }
}

onMounted(async () => {
  await loadRequests()
  await loadOptions()
  await loadGpuLoad()
  await loadRouteRules()
  try {
    baseModelOptions.value = await baseModelsApi.listAll()
  } catch { baseModelOptions.value = [] }
  try {
    finetunedModelOptions.value = await modelsApi.listAll()
  } catch { finetunedModelOptions.value = [] }
  buildModelChainOptions()
})
</script>

<style scoped>
.api-example { white-space: pre-wrap; overflow-wrap: anywhere; padding: 16px; background: var(--el-fill-color-light); border-radius: 6px; line-height: 1.7; }
.answer-text { white-space: pre-wrap; overflow-wrap: anywhere; line-height: 1.7; }
.page-header { margin-bottom: 16px; }
.page-title { margin: 0 0 4px 0; font-size: 18px; }
.page-desc { margin: 0; color: var(--el-text-color-secondary); font-size: 13px; }
.filter-row { display: flex; flex-wrap: wrap; align-items: center; gap: 12px; margin-bottom: 12px; }
.gpu-load { margin-bottom: 12px; font-size: 13px; }
.result-table { margin-top: 12px; }
.route-result { margin-top: 12px; }
.model-chain-hint { font-size: 13px; color: var(--el-text-color-secondary); }
.tip { color: var(--el-text-color-secondary); font-size: 13px; padding: 16px 0; }
.rules-card { margin-top: 24px; }
.rules-card :deep(.el-card__header) { display: flex; justify-content: space-between; align-items: center; }
.model-chain-editor { display: flex; flex-direction: column; gap: 8px; }
.chain-row { display: flex; align-items: center; gap: 8px; }
.form-hint { font-size: 12px; color: var(--el-text-color-secondary); margin-top: 4px; }
.image-preview { margin-top: 8px; }
.image-preview img { max-width: 100%; max-height: 180px; object-fit: contain; display: block; }
</style>

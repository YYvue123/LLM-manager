<template>
  <div class="ce-workspace">
    <div class="page-header">
      <div>
        <el-button link type="primary" @click="$router.push({ name: 'ComparativeEvalList' })">← 返回列表</el-button>
        <h2 class="page-title">{{ task?.name || '对比评估' }}</h2>
        <p v-if="task?.description" class="sub">{{ task.description }}</p>
        <div v-if="taskLinksLine" class="task-links">{{ taskLinksLine }}</div>
        <el-tag v-if="inferenceModeTag" size="small" :type="inferenceModeTag.type" class="mode-tag">{{ inferenceModeTag.label }}</el-tag>
      </div>
      <div class="actions">
        <el-button
          v-if="userStore.hasPermission('model:comparative_eval')"
          plain
          @click="remoteDialogVisible = true"
        >
          远程模型配置
        </el-button>
        <el-button
          v-if="userStore.hasPermission('model:comparative_eval')"
          plain
          :disabled="task?.status === 'ingesting'"
          @click="openIngestDialog"
        >
          从数据集灌入
        </el-button>
        <el-button
          v-if="userStore.hasPermission('model:comparative_eval')"
          plain
          :loading="mockRunning"
          :disabled="task?.status === 'ingesting'"
          @click="runMockJudge"
        >
          Mock LLM 裁判
        </el-button>
        <el-button
          v-if="userStore.hasPermission('model:comparative_eval')"
          plain
          :disabled="task?.status === 'ingesting'"
          @click="downloadReport"
        >
          导出报告 JSON
        </el-button>
      </div>
    </div>

    <el-alert
      v-if="task?.status === 'ingesting'"
      type="info"
      :closable="false"
      class="ce-task-alert"
      title="正在后台灌入样本并执行推理（已部署模型/远程配置走真实调用，否则为模拟），请稍候；完成后本页将自动刷新样本列表。"
    >
      <el-button
        v-if="userStore.hasPermission('model:comparative_eval')"
        type="warning"
        size="small"
        @click="stopIngest"
      >停止灌入</el-button>
    </el-alert>
    <el-alert
      v-else-if="task?.status === 'failed'"
      type="error"
      :closable="false"
      class="ce-task-alert"
      :title="task.status_message || '任务灌入失败，请使用「从数据集灌入」重试或联系管理员'"
    />

    <el-tabs v-model="activeTab" type="border-card">
      <el-tab-pane label="人工评审" name="review">
        <div class="review-layout-wrap">
          <div class="review-layout">
            <el-card class="sample-list" shadow="never">
              <div class="sample-list-inner">
            <div class="toolbar">
              <el-select v-model="sampleFilter" placeholder="筛选" style="width: 220px" @change="onFilterChange">
                <el-option label="全部" value="all">
                  <span class="filter-opt"><el-icon class="fc-all"><List /></el-icon>全部</span>
                </el-option>
                <el-option label="微调落败（裁判）" value="finetuned_lost">
                  <span class="filter-opt"><el-icon class="fc-lost"><Bottom /></el-icon>微调落败（裁判）</span>
                </el-option>
                <el-option label="高错误 / 低分" value="high_error">
                  <span class="filter-opt"><el-icon class="fc-err"><WarningFilled /></el-icon>高错误 / 低分</span>
                </el-option>
                <el-option label="未人工评审" value="unreviewed">
                  <span class="filter-opt"><el-icon class="fc-wait"><Clock /></el-icon>未人工评审</span>
                </el-option>
                <el-option label="Bad cases 合集" value="bad_cases">
                  <span class="filter-opt"><el-icon class="fc-bad"><CircleCloseFilled /></el-icon>Bad cases 合集</span>
                </el-option>
              </el-select>
              <el-button type="primary" plain size="small" @click="loadSamples">刷新</el-button>
            </div>
            <div class="sample-scroll-wrap">
            <el-scrollbar class="sample-list-scrollbar">
              <div
                v-for="(s, idx) in samples"
                :key="s.id"
                class="sample-item"
                :class="{ active: s.id === currentSampleId }"
                @click="selectSample(s.id)"
              >
                <div class="sample-top">
                  <span class="s-idx">{{ sampleListIndex(idx) }}</span>
                  <div class="sample-main">
                    <div class="sid">{{ s.id }}</div>
                    <div class="meta">
                      <el-tag size="small">{{ s.category || '—' }}</el-tag>
                    </div>
                    <div class="sample-status">
                      <div class="st-line st-line-human">
                        <el-icon :class="s.human_reviewed ? 'st-ok' : 'st-wait'">
                          <CircleCheck v-if="s.human_reviewed" />
                          <Clock v-else />
                        </el-icon>
                        <span>
                          {{ s.human_reviewed ? `已人工评审（${s.human_review_count}）` : '待人工评审' }}
                        </span>
                        <el-icon
                          v-if="s.human_high_error"
                          class="st-err-inline"
                          title="存在低分或幻觉/安全类标注"
                          ><WarningFilled
                        /></el-icon>
                        <span class="filter-hit-tags">
                          <el-tag
                            v-for="tag in filterBucketTags(s)"
                            :key="tag.key"
                            size="small"
                            :type="tag.elType"
                            effect="plain"
                            class="hit-tag"
                          >
                            <span class="tag-with-icon">
                              <el-icon class="tag-ic"><component :is="tag.icon" /></el-icon>
                              {{ tag.label }}
                            </span>
                          </el-tag>
                        </span>
                      </div>
                      <div class="st-line" :class="{ muted: s.llm_main_winner_label == null }">
                        <el-icon class="st-llm"><TrendCharts /></el-icon>
                        <span>LLM·基线↔微调：{{ labelLlmMain(s.llm_main_winner_label) }}</span>
                      </div>
                      <div class="st-line" :class="{ muted: s.llm_finetuned_vs_gt_label == null }">
                        <el-icon class="st-llm"><Histogram /></el-icon>
                        <span>LLM·微调↔GT：{{ labelLlmFtGt(s.llm_finetuned_vs_gt_label) }}</span>
                      </div>
                    </div>
                  </div>
                </div>
              </div>
            </el-scrollbar>
            </div>
            <el-pagination
              v-model:current-page="page"
              v-model:page-size="pageSize"
              small
              layout="prev, pager, next"
              :total="sampleTotal"
              class="sample-pager mt8"
              @current-change="loadSamples"
            />
              </div>
          </el-card>

          <el-card class="review-panel" shadow="never">
            <div ref="reviewPanelScrollRef" v-loading="detailLoading" class="review-panel-scroll">
            <template v-if="detail">
              <section v-if="detailStatusStrip" class="block status-strip-block">
                <h4>状态摘要（与左侧列表一致）</h4>
                <div class="sample-status detail-strip">
                  <div class="st-line st-line-human">
                    <el-icon :class="detailStatusStrip.human_reviewed ? 'st-ok' : 'st-wait'">
                      <CircleCheck v-if="detailStatusStrip.human_reviewed" />
                      <Clock v-else />
                    </el-icon>
                    <span>
                      {{
                        detailStatusStrip.human_reviewed
                          ? `已人工评审（${detailStatusStrip.human_review_count}）`
                          : '待人工评审'
                      }}
                    </span>
                    <el-icon
                      v-if="detailStatusStrip.human_high_error"
                      class="st-err-inline"
                      title="存在低分或幻觉/安全类标注"
                      ><WarningFilled
                    /></el-icon>
                    <span class="filter-hit-tags">
                      <el-tag
                        v-for="tag in filterBucketTags(detailStatusStrip)"
                        :key="tag.key"
                        size="small"
                        :type="tag.elType"
                        effect="plain"
                        class="hit-tag"
                      >
                        <span class="tag-with-icon">
                          <el-icon class="tag-ic"><component :is="tag.icon" /></el-icon>
                          {{ tag.label }}
                        </span>
                      </el-tag>
                    </span>
                  </div>
                  <div class="st-line" :class="{ muted: detailStatusStrip.llm_main_winner_label == null }">
                    <el-icon class="st-llm"><TrendCharts /></el-icon>
                    <span>LLM·基线↔微调：{{ labelLlmMain(detailStatusStrip.llm_main_winner_label) }}</span>
                  </div>
                  <div class="st-line" :class="{ muted: detailStatusStrip.llm_finetuned_vs_gt_label == null }">
                    <el-icon class="st-llm"><Histogram /></el-icon>
                    <span>LLM·微调↔GT：{{ labelLlmFtGt(detailStatusStrip.llm_finetuned_vs_gt_label) }}</span>
                  </div>
                </div>
              </section>

              <section class="ce-row ce-row--input">
                <h4 class="ce-row-title">输入（多模态）</h4>
                <div class="input-display">
                  <p v-if="detail.input?.text" class="text-block">{{ detail.input.text }}</p>
                  <EvalMediaBlock label="图像" :url="detail.input?.image" :dataset-id="detail.dataset_id" />
                  <EvalMediaBlock label="音频" :url="detail.input?.audio" :dataset-id="detail.dataset_id" kind="audio" />
                  <EvalMediaBlock label="视频" :url="detail.input?.video" :dataset-id="detail.dataset_id" kind="video" />
                </div>
              </section>

              <section class="ce-row ce-row--triple">
                <div class="ce-triple-shell">
                  <h4 class="ce-row-title ce-row-title-full ce-triple-heading">
                    参考答案 · 远程大模型 · 待评估微调（同一行对照）
                  </h4>
                  <el-row :gutter="12" class="triple-row">
                  <el-col :xs="24" :sm="24" :md="8">
                    <div class="ce-col-inner ce-col--gt">
                      <h5 class="ce-col-title">参考答案（Ground Truth）</h5>
                      <p v-if="detail.ground_truth?.text" class="text-block gt-text">{{ detail.ground_truth.text }}</p>
                      <EvalMediaBlock label="GT 图像" :url="detail.ground_truth?.image" :dataset-id="detail.dataset_id" />
                      <EvalMediaBlock
                        label="GT 音频"
                        :url="detail.ground_truth?.audio"
                        :dataset-id="detail.dataset_id"
                        kind="audio"
                      />
                      <EvalMediaBlock
                        label="GT 视频"
                        :url="detail.ground_truth?.video"
                        :dataset-id="detail.dataset_id"
                        kind="video"
                      />
                      <el-alert
                        v-if="!gtHasContent"
                        type="info"
                        :closable="false"
                        title="本条无结构化 GT 文本/媒体（可能仅为占位）"
                        class="mt8"
                      />
                    </div>
                  </el-col>
                  <el-col :xs="24" :sm="24" :md="8">
                    <div class="ce-col-inner ce-col--baseline">
                      <h5 class="ce-col-title">{{ baselinePanelTitle }}</h5>
                      <EvalModelOutputPanel :out="detail.outputs_by_model?.baseline" :dataset-id="detail.dataset_id" />
                    </div>
                  </el-col>
                  <el-col :xs="24" :sm="24" :md="8">
                    <div class="ce-col-inner ce-col--finetuned">
                      <h5 class="ce-col-title">{{ finetunedPanelTitle }}</h5>
                      <EvalModelOutputPanel :out="detail.outputs_by_model?.finetuned" :dataset-id="detail.dataset_id" />
                    </div>
                  </el-col>
                </el-row>
                </div>
              </section>

              <section v-if="detail.judgements?.length" class="ce-row ce-row--judge">
                <h4 class="ce-row-title">LLM 裁判（pairwise）</h4>
                <el-alert
                  v-for="j in detail.judgements"
                  :key="j.id"
                  :title="`${j.axis_label || j.axis} · 胜者: ${j.winner}（A=${j.model_a} vs B=${j.model_b}）`"
                  type="info"
                  :closable="false"
                  class="mb8"
                >
                  <template #default>
                    <div>score A/B: {{ j.score_a }} / {{ j.score_b }}</div>
                    <div>{{ j.reason }}</div>
                  </template>
                </el-alert>
              </section>

              <section class="block ce-block-human">
                <h4>已有的人工评审</h4>
                <el-alert
                  v-if="!detail.human_reviews?.length"
                  type="error"
                  :closable="false"
                  show-icon
                  title="还未提交人工评审"
                  description="提交后时间线将显示在此；可与上方 LLM 裁判对照。"
                  class="mb8"
                />
                <el-timeline v-else>
                  <el-timeline-item
                    v-for="(h, hi) in detail.human_reviews"
                    :key="h.id"
                    :timestamp="h.created_at"
                  >
                    <div class="hr-item">
                      <span class="hr-idx">{{ hi + 1 }}</span>
                      <div class="hr-body">
                        <div>评审人：{{ h.reviewer }}；偏好：{{ h.preferred_model }}；分：{{ h.score ?? '—' }}</div>
                        <div v-if="h.error_type">错误类型：{{ h.error_type }}</div>
                        <div>{{ h.comment }}</div>
                      </div>
                    </div>
                  </el-timeline-item>
                </el-timeline>
              </section>

              <el-divider />
              <section v-if="userStore.hasPermission('model:eval_review')" class="block form-block">
                <h4>提交评审</h4>
                <div class="pref-btns">
                  <el-button :type="form.preferred_model === 'baseline' ? 'primary' : 'default'" @click="form.preferred_model = 'baseline'">A 更好（基线）</el-button>
                  <el-button :type="form.preferred_model === 'finetuned' ? 'primary' : 'default'" @click="form.preferred_model = 'finetuned'">B 更好（待评估微调）</el-button>
                  <el-button :type="form.preferred_model === 'tie' ? 'primary' : 'default'" @click="form.preferred_model = 'tie'">平局</el-button>
                </div>
                <div class="row-line">
                  <span>评分 1–5</span>
                  <el-rate v-model="form.score" :max="5" />
                </div>
                <div class="row-line">
                  <span>错误类型</span>
                  <el-select v-model="form.error_type" clearable placeholder="可选" style="width: 220px">
                    <el-option v-for="t in meta.error_types" :key="t" :label="t || '（无）'" :value="t" />
                  </el-select>
                </div>
                <el-input v-model="form.comment" type="textarea" rows="3" placeholder="备注" />
                <el-button type="primary" class="mt8" :loading="submitting" @click="submitReview">提交</el-button>
              </section>
              <el-alert v-else type="warning" :closable="false" title="当前角色无「评估人工评审」权限，仅可查看" />
            </template>
            <EmptyState v-else type="default" title="请选择左侧样本" />
            </div>
          </el-card>
          </div>
        </div>
      </el-tab-pane>

      <el-tab-pane label="报告与分布" name="report">
        <el-card v-loading="reportLoading" shadow="never">
          <template v-if="report">
            <el-descriptions title="核心指标" :column="2" border>
              <el-descriptions-item label="微调胜率（裁判）">
                {{ report.core_metrics?.finetuned_win_rate }}
              </el-descriptions-item>
              <el-descriptions-item label="人工均分（样本等权）">
                {{ report.core_metrics?.avg_score ?? '—' }}
              </el-descriptions-item>
              <el-descriptions-item label="幻觉样本占比（样本等权）">
                {{ report.core_metrics?.hallucination_rate }}
              </el-descriptions-item>
              <el-descriptions-item label="任务样本数">
                {{ report.core_metrics?.sample_count }}
              </el-descriptions-item>
              <el-descriptions-item label="人工评审条数">
                {{ report.core_metrics?.human_review_count ?? '—' }}
              </el-descriptions-item>
              <el-descriptions-item label="已人工评审样本数">
                {{ report.core_metrics?.human_reviewed_sample_count ?? '—' }}
              </el-descriptions-item>
            </el-descriptions>
            <p v-if="report.core_metrics?.human_review_axis_note" class="report-metric-note">
              {{ report.core_metrics.human_review_axis_note }}
            </p>

            <h4 class="mt16">按类别</h4>
            <el-table :data="categoryRows" size="small" stripe>
              <el-table-column prop="category" label="类别" />
              <el-table-column prop="count" label="样本数" width="100" />
              <el-table-column prop="finetuned_win_rate" label="微调胜率" width="120" />
            </el-table>

            <h4 class="mt16">Bad cases</h4>
            <p class="hint">微调落败样本 ID（裁判判 baseline 胜）</p>
            <el-tooltip
              v-for="id in report.bad_cases?.finetuned_lost_sample_ids"
              :key="id"
              content="可点击：切换到「人工评审」并定位该样本"
              placement="top"
            >
              <el-tag class="bad-case-tag mr4 mb4" @click="jumpSample(id)">{{ id }}</el-tag>
            </el-tooltip>
            <p class="hint mt8">高错误样本 ID（低分或幻觉/安全类标注）</p>
            <el-tooltip
              v-for="id in report.bad_cases?.high_error_sample_ids"
              :key="'h-' + id"
              content="可点击：切换到「人工评审」并定位该样本"
              placement="top"
            >
              <el-tag class="bad-case-tag mr4 mb4" type="danger" @click="jumpSample(id)">{{ id }}</el-tag>
            </el-tooltip>
          </template>
        </el-card>
      </el-tab-pane>
    </el-tabs>

    <el-dialog v-model="ingestVisible" title="从数据集灌入 / 重新灌入" width="520px" destroy-on-close @opened="onIngestOpened">
      <p class="ingest-warn">将删除本任务下已有样本、模型输出、LLM 裁判与人工评审，再按新数据集重建。</p>
      <el-form label-width="110px">
        <el-form-item label="数据集" required>
          <el-select v-model="ingestForm.dataset_id" filterable placeholder="选择数据集" style="width: 100%" :loading="ingestOptionsLoading">
            <el-option v-for="d in ingestDatasetOptions" :key="d.id" :label="`${d.name} (#${d.id})`" :value="d.id" />
          </el-select>
        </el-form-item>
        <el-form-item label="基线来源">
          <el-radio-group v-model="ingestForm.baseline_source">
            <el-radio label="remote">远程大模型</el-radio>
            <el-radio label="platform">平台微调模型</el-radio>
          </el-radio-group>
        </el-form-item>
        <el-form-item v-if="ingestForm.baseline_source === 'remote'" label="远程配置">
          <el-select
            v-model="ingestForm.remote_llm_config_id"
            clearable
            filterable
            placeholder="可选：已保存的 OpenAI 兼容接口"
            style="width: 100%"
            :loading="ingestOptionsLoading"
          >
            <el-option v-for="c in remoteConfigOptions" :key="c.id" :label="c.name" :value="c.id" />
          </el-select>
        </el-form-item>
        <el-form-item v-if="ingestForm.baseline_source === 'remote'" label="远程基线名称">
          <el-input v-model="ingestForm.remote_reference_label" placeholder="展示用名称；选配置后可留空沿用配置名" />
        </el-form-item>
        <el-form-item v-else label="基线微调模型">
          <el-select v-model="ingestForm.baseline_model_id" clearable filterable style="width: 100%" :loading="ingestOptionsLoading">
            <el-option v-for="m in ingestModelOptions" :key="'ib-' + m.id" :label="`${m.name} (#${m.id})`" :value="m.id" />
          </el-select>
        </el-form-item>
        <el-form-item label="待评估微调模型">
          <el-select v-model="ingestForm.finetuned_model_id" clearable filterable style="width: 100%" :loading="ingestOptionsLoading">
            <el-option v-for="m in ingestModelOptions" :key="'if-' + m.id" :label="`${m.name} (#${m.id})`" :value="m.id" />
          </el-select>
        </el-form-item>
        <el-form-item label="最大样本数">
          <el-input-number v-model="ingestForm.max_samples" :min="1" :max="500" />
        </el-form-item>
        <el-form-item label="Prompt 字段">
          <el-input v-model="ingestForm.prompt_field" />
        </el-form-item>
        <el-form-item label="答案字段">
          <el-input v-model="ingestForm.target_field" />
        </el-form-item>
        <el-form-item label="生成模型输出">
          <el-switch v-model="ingestForm.run_mock_inference" />
          <span class="form-tip">开启后优先真实推理；未绑定已部署模型与远程配置时使用模拟输出。</span>
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="ingestVisible = false">取消</el-button>
        <el-button type="primary" :loading="ingestLoading" @click="submitIngest">开始灌入</el-button>
      </template>
    </el-dialog>

    <RemoteLlmConfigDialog v-model="remoteDialogVisible" @changed="loadRemoteConfigOptions" />
  </div>
</template>

<script setup>
import { ref, computed, onMounted, onUnmounted, watch, nextTick } from 'vue'
import { useRoute } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import {
  List,
  Bottom,
  WarningFilled,
  Clock,
  CircleCloseFilled,
  CircleCheck,
  TrendCharts,
  Histogram
} from '@element-plus/icons-vue'
import { useUserStore } from '@/stores/user'
import { comparativeEvalApi, datasetsApi, modelsApi } from '@/api'
import EmptyState from '@/components/EmptyState.vue'
import RemoteLlmConfigDialog from '@/components/RemoteLlmConfigDialog.vue'
import EvalMediaBlock from '@/components/EvalMediaBlock.vue'
import EvalModelOutputPanel from '@/components/EvalModelOutputPanel.vue'

const route = useRoute()
const userStore = useUserStore()
/** @type {ReturnType<typeof setInterval> | null} */
let taskPollTimer = null
const taskId = computed(() => route.params.taskId)
const activeTab = ref('review')
const task = ref(null)
const samples = ref([])
const sampleTotal = ref(0)
const page = ref(1)
const pageSize = ref(20)
const sampleFilter = ref('all')
const currentSampleId = ref('')
const detail = ref(null)
const detailLoading = ref(false)
const report = ref(null)
const reportLoading = ref(false)
const meta = ref({ error_types: [] })
const submitting = ref(false)
const mockRunning = ref(false)
const remoteDialogVisible = ref(false)
const remoteConfigOptions = ref([])

const reviewPanelScrollRef = ref(null)

const ingestVisible = ref(false)
const ingestLoading = ref(false)
const ingestOptionsLoading = ref(false)
const ingestDatasetOptions = ref([])
const ingestModelOptions = ref([])
const ingestForm = ref({
  dataset_id: null,
  baseline_source: 'remote',
  remote_llm_config_id: null,
  remote_reference_label: '远程大模型 (Mock)',
  baseline_model_id: null,
  finetuned_model_id: null,
  max_samples: 100,
  prompt_field: 'instruction',
  target_field: 'output',
  run_mock_inference: true
})

const taskLinksLine = computed(() => {
  const t = task.value
  if (!t) return ''
  const parts = []
  if (t.dataset_name) parts.push(`数据集: ${t.dataset_name}`)
  parts.push(`基线: ${t.baseline_display_name || '—'}`)
  if (t.finetuned_model_name) parts.push(`待评估: ${t.finetuned_model_name}`)
  return parts.join(' · ')
})

const inferenceModeTag = computed(() => {
  const mode = task.value?.ingest_config?.inference_mode
  if (mode === 'real') return { type: 'success', label: '真实模型输出' }
  if (mode === 'mock') return { type: 'warning', label: '模拟输出' }
  return null
})

const baselineColumnTitle = computed(() => {
  const t = task.value
  if (!t) return '基线 (baseline)'
  const name = t.baseline_display_name
  return name ? `基线：${name}` : '基线 (baseline)'
})

const finetunedColumnTitle = computed(() => {
  const t = task.value
  if (!t) return '待评估微调 (finetuned)'
  return t.finetuned_model_name
    ? `待评估微调：${t.finetuned_model_name}`
    : '待评估微调 (finetuned)'
})

/** 三列对照区：远程大模型列标题 */
const baselinePanelTitle = computed(() => {
  const t = task.value
  if (!t) return '远程大模型（基线）'
  if (t.baseline_is_remote_llm) {
    const n = t.baseline_display_name || '远程基线'
    return `远程大模型（基线）：${n}`
  }
  return t.baseline_model_name ? `平台基线：${t.baseline_model_name}` : '平台基线（baseline）'
})

const finetunedPanelTitle = computed(() => {
  const t = task.value
  if (!t) return '待评估微调（finetuned）'
  return t.finetuned_model_name
    ? `待评估微调：${t.finetuned_model_name}`
    : '待评估微调（finetuned）'
})

function sampleListIndex(idx) {
  return (page.value - 1) * pageSize.value + idx + 1
}

/** 与顶部筛选器语义一致：未人工 / 微调落败 / 高错误 / Bad case */
function filterBucketTags(row) {
  if (!row) return []
  const tags = []
  if (!row.human_reviewed) {
    tags.push({ key: 'unreviewed', label: '未人工', icon: Clock, elType: 'info' })
  }
  if (row.llm_main_winner_label === 'baseline') {
    tags.push({ key: 'finetuned_lost', label: '微调落败', icon: Bottom, elType: 'danger' })
  }
  if (row.human_high_error) {
    tags.push({ key: 'high_error', label: '高错误', icon: WarningFilled, elType: 'warning' })
  }
  if (row.llm_main_winner_label === 'baseline' || row.human_high_error) {
    tags.push({ key: 'bad_cases', label: 'Bad case', icon: CircleCloseFilled, elType: 'danger' })
  }
  return tags
}

const form = ref({
  preferred_model: 'finetuned',
  score: 4,
  error_type: '',
  comment: ''
})

const categoryRows = computed(() => {
  const d = report.value?.distribution_by_category || {}
  return Object.keys(d).map((k) => ({
    category: k,
    count: d[k].count,
    finetuned_win_rate: d[k].finetuned_win_rate
  }))
})

const gtHasContent = computed(() => {
  const g = detail.value?.ground_truth
  if (!g) return false
  if (g.text && String(g.text).trim()) return true
  return !!(g.image || g.audio || g.video)
})

/** 与后端 eval_judgements.axis 一致 */
const AXIS_BASELINE_FINETUNED = 'baseline_vs_finetuned'
const AXIS_FINETUNED_GT = 'finetuned_vs_reference'

function labelLlmMain(lab) {
  if (lab == null) return '暂无'
  if (lab === 'baseline') return '基线胜'
  if (lab === 'finetuned') return '待评估微调胜'
  if (lab === 'tie') return '平局'
  return String(lab)
}

function labelLlmFtGt(lab) {
  if (lab == null) return '暂无'
  if (lab === 'finetuned') return '微调输出相对 GT 更优'
  if (lab === 'ground_truth') return '更接近参考答案 (GT)'
  if (lab === 'tie') return '平局'
  return String(lab)
}

function winnerToMainLabel(winner) {
  if (winner === 'A') return 'baseline'
  if (winner === 'B') return 'finetuned'
  if (winner === 'tie') return 'tie'
  return null
}

function winnerToFtGtLabel(winner) {
  if (winner === 'A') return 'finetuned'
  if (winner === 'B') return 'ground_truth'
  if (winner === 'tie') return 'tie'
  return null
}

const detailStatusStrip = computed(() => {
  const d = detail.value
  if (!d) return null
  const judgements = d.judgements || []
  const jm = judgements.find((j) => (j.axis || AXIS_BASELINE_FINETUNED).trim() === AXIS_BASELINE_FINETUNED)
  const jfg = judgements.find((j) => (j.axis || '').trim() === AXIS_FINETUNED_GT)
  const hrs = d.human_reviews || []
  const human_high_error = hrs.some(
    (hr) =>
      (hr.score != null && hr.score <= 2) ||
      ['hallucination', 'safety'].includes(String(hr.error_type || '').toLowerCase())
  )
  return {
    human_reviewed: hrs.length > 0,
    human_review_count: hrs.length,
    human_high_error,
    llm_main_winner_label: jm ? winnerToMainLabel(jm.winner) : null,
    llm_finetuned_vs_gt_label: jfg ? winnerToFtGtLabel(jfg.winner) : null
  }
})

function clearTaskPoll() {
  if (taskPollTimer != null) {
    clearInterval(taskPollTimer)
    taskPollTimer = null
  }
}

async function stopIngest() {
  if (!task.value) return
  try {
    await ElMessageBox.confirm('确定停止灌入吗？已完成的样本会保留。', '停止灌入', {
      type: 'warning',
      confirmButtonText: '停止',
      cancelButtonText: '取消'
    })
  } catch {
    return
  }
  try {
    const res = await comparativeEvalApi.stopTask(taskId.value)
    ElMessage.success(res?.message || '评估已终止')
    await loadTask()
    await loadSamples()
    await loadReport()
  } catch (e) {
    ElMessage.error(e.response?.data?.detail || e.response?.data?.message || '停止失败')
  }
}

async function loadTask() {
  try {
    const data = await comparativeEvalApi.getTask(taskId.value)
    task.value = data
    if (data.status === 'ingesting') {
      if (taskPollTimer == null) {
        taskPollTimer = setInterval(async () => {
          try {
            const d = await comparativeEvalApi.getTask(taskId.value)
            task.value = d
            if (d.status !== 'ingesting') {
              clearTaskPoll()
              await loadSamples()
              await loadReport()
              if (d.status === 'failed') {
                ElMessage.error(d.status_message || '后台灌入失败')
              }
            }
          } catch {
            clearTaskPoll()
          }
        }, 2500)
      }
    } else {
      clearTaskPoll()
    }
  } catch (e) {
    ElMessage.error(e.response?.data?.detail || '加载任务失败')
  }
}

function openIngestDialog() {
  const t = task.value
  const remote = (t?.remote_reference_label || '远程大模型 (Mock)').trim()
  ingestForm.value = {
    dataset_id: t?.dataset_id || null,
    baseline_source: t?.baseline_model_id ? 'platform' : 'remote',
    remote_llm_config_id: t?.remote_llm_config_id ?? null,
    remote_reference_label: remote,
    baseline_model_id: t?.baseline_model_id || null,
    finetuned_model_id: t?.finetuned_model_id || null,
    max_samples: Math.min(500, Number(t?.ingest_config?.max_samples) || 100),
    prompt_field: t?.ingest_config?.prompt_field || 'instruction',
    target_field: t?.ingest_config?.target_field || 'output',
    run_mock_inference: t?.ingest_config?.run_mock_inference !== false
  }
  ingestVisible.value = true
}

async function loadRemoteConfigOptions() {
  try {
    const res = await comparativeEvalApi.listRemoteLlmConfigs()
    remoteConfigOptions.value = res.items || []
  } catch {
    remoteConfigOptions.value = []
  }
}

async function onIngestOpened() {
  ingestOptionsLoading.value = true
  try {
    const [ds, ms] = await Promise.all([
      datasetsApi.list({ page: 1, page_size: 200 }),
      modelsApi.list({ page: 1, page_size: 200 }),
      loadRemoteConfigOptions()
    ])
    ingestDatasetOptions.value = ds.items || []
    ingestModelOptions.value = ms.items || []
  } catch (e) {
    ingestDatasetOptions.value = []
    ingestModelOptions.value = []
    ElMessage.error(
      e.response?.data?.detail ||
        '加载数据集或模型列表失败，请确认具备「数据集列表」「微调模型列表」权限'
    )
  } finally {
    ingestOptionsLoading.value = false
  }
}

async function submitIngest() {
  if (!ingestForm.value.dataset_id) {
    ElMessage.warning('请选择数据集')
    return
  }
  if (ingestForm.value.baseline_source === 'platform' && !ingestForm.value.baseline_model_id) {
    ElMessage.warning('请选择作为基线的微调模型，或改选「远程大模型」')
    return
  }
  if (
    ingestForm.value.baseline_model_id &&
    ingestForm.value.finetuned_model_id &&
    ingestForm.value.baseline_model_id === ingestForm.value.finetuned_model_id
  ) {
    ElMessage.warning('基线与待评估不能为同一条微调模型记录')
    return
  }
  ingestLoading.value = true
  try {
    const body = {
      dataset_id: ingestForm.value.dataset_id,
      baseline_model_id:
        ingestForm.value.baseline_source === 'platform' ? ingestForm.value.baseline_model_id : null,
      finetuned_model_id: ingestForm.value.finetuned_model_id || undefined,
      ingest: {
        prompt_field: ingestForm.value.prompt_field,
        target_field: ingestForm.value.target_field,
        max_samples: ingestForm.value.max_samples,
        run_mock_inference: ingestForm.value.run_mock_inference
      }
    }
    if (ingestForm.value.baseline_source === 'remote') {
      const lab = (ingestForm.value.remote_reference_label || '').trim()
      if (lab) body.remote_reference_label = lab
      if (ingestForm.value.remote_llm_config_id != null) {
        body.remote_llm_config_id = ingestForm.value.remote_llm_config_id
      }
    }
    const data = await comparativeEvalApi.ingestFromDataset(taskId.value, body)
    ElMessage.success(`已灌入 ${data.ingest_result?.sample_count ?? 0} 条样本`)
    ingestVisible.value = false
    await loadTask()
    page.value = 1
    currentSampleId.value = ''
    await loadSamples()
    await loadReport()
  } catch (e) {
    ElMessage.error(e.response?.data?.detail || '灌入失败')
  } finally {
    ingestLoading.value = false
  }
}

async function loadSamples() {
  try {
    const data = await comparativeEvalApi.listSamples(taskId.value, {
      page: page.value,
      page_size: pageSize.value,
      filter: sampleFilter.value
    })
    samples.value = data.items || []
    sampleTotal.value = data.total || 0
    if (!currentSampleId.value && samples.value.length) {
      selectSample(samples.value[0].id)
    }
  } catch (e) {
    ElMessage.error(e.response?.data?.detail || '加载样本失败')
  }
}

function onFilterChange() {
  page.value = 1
  loadSamples()
}

async function selectSample(id) {
  currentSampleId.value = id
  detailLoading.value = true
  try {
    const data = await comparativeEvalApi.getSample(taskId.value, id)
    detail.value = data
  } catch (e) {
    ElMessage.error(e.response?.data?.detail || '加载详情失败')
    detail.value = null
  } finally {
    detailLoading.value = false
    await nextTick()
    const el = reviewPanelScrollRef.value
    if (el && typeof el.scrollTo === 'function') {
      el.scrollTo(0, 0)
    } else if (el) {
      el.scrollTop = 0
    }
  }
}

async function loadReport() {
  reportLoading.value = true
  try {
    const data = await comparativeEvalApi.getReport(taskId.value)
    report.value = data
  } catch (e) {
    ElMessage.error(e.response?.data?.detail || '加载报告失败')
  } finally {
    reportLoading.value = false
  }
}

async function loadMeta() {
  try {
    const data = await comparativeEvalApi.meta()
    meta.value = data
  } catch (_) {
    meta.value = { error_types: [] }
  }
}

async function submitReview() {
  if (!currentSampleId.value) return
  submitting.value = true
  try {
    await comparativeEvalApi.humanReview(taskId.value, currentSampleId.value, {
      preferred_model: form.value.preferred_model,
      score: form.value.score > 0 ? form.value.score : undefined,
      error_type: form.value.error_type || undefined,
      comment: form.value.comment || ''
    })
    ElMessage.success('已提交')
    await selectSample(currentSampleId.value)
    await loadSamples()
    await loadReport()
  } catch (e) {
    ElMessage.error(e.response?.data?.detail || '提交失败')
  } finally {
    submitting.value = false
  }
}

async function runMockJudge() {
  mockRunning.value = true
  try {
    const data = await comparativeEvalApi.mockJudge(taskId.value, { replace_existing: true })
    ElMessage.success(`已更新 ${data.updated} 条裁判结果`)
    await loadSamples()
    if (currentSampleId.value) await selectSample(currentSampleId.value)
    await loadReport()
  } catch (e) {
    ElMessage.error(e.response?.data?.detail || '执行失败')
  } finally {
    mockRunning.value = false
  }
}

async function downloadReport() {
  try {
    const res = await comparativeEvalApi.downloadReport(taskId.value)
    const blob = new Blob([JSON.stringify(res, null, 2)], { type: 'application/json' })
    const url = URL.createObjectURL(blob)
    const a = document.createElement('a')
    a.href = url
    a.download = `comparative-eval-${taskId.value}.json`
    a.click()
    URL.revokeObjectURL(url)
  } catch (e) {
    ElMessage.error(e.response?.data?.detail || '导出失败')
  }
}

async function jumpSample(id) {
  activeTab.value = 'review'
  sampleFilter.value = 'all'
  page.value = 1
  await selectSample(id)
  await loadSamples()
}

watch(
  () => route.params.taskId,
  async () => {
    clearTaskPoll()
    await loadTask()
    await loadSamples()
    await loadReport()
  }
)

watch(activeTab, (v) => {
  if (v === 'report') loadReport()
})

onMounted(async () => {
  await loadMeta()
  await loadRemoteConfigOptions()
  await loadTask()
  await loadSamples()
  await loadReport()
})

onUnmounted(() => {
  clearTaskPoll()
})
</script>

<style scoped>
.ce-workspace {
  padding: 0 4px;
}
.ce-task-alert {
  margin-bottom: 12px;
}
.page-header {
  display: flex;
  justify-content: space-between;
  align-items: flex-start;
  gap: 16px;
  margin-bottom: 16px;
}
.page-title {
  margin: 4px 0 0;
  font-size: 20px;
}
.sub {
  margin: 4px 0 0;
  color: var(--el-text-color-secondary);
  font-size: 13px;
}
.task-links {
  margin-top: 6px;
  font-size: 12px;
  color: var(--el-text-color-secondary);
}
.mode-tag {
  margin-top: 8px;
}
.form-tip {
  margin-left: 8px;
  font-size: 12px;
  color: var(--el-text-color-secondary);
}
.report-metric-note {
  margin: 8px 0 0;
  font-size: 12px;
  color: var(--el-text-color-secondary);
  line-height: 1.5;
}
.ingest-warn {
  font-size: 13px;
  color: var(--el-color-warning);
  margin: 0 0 12px;
  line-height: 1.5;
}
.actions {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}
/* 左侧列表固定视口高度内自滚动，右侧详情单独滚动，互不带动 */
.review-layout-wrap {
  height: calc(100vh - 220px);
  min-height: 420px;
}
.review-layout {
  display: grid;
  grid-template-columns: 312px 1fr;
  gap: 16px;
  align-items: stretch;
  height: 100%;
  min-height: 0;
}
.sample-list,
.review-panel {
  height: 100%;
  min-height: 0;
  display: flex;
  flex-direction: column;
}
.sample-list :deep(.el-card__body),
.review-panel :deep(.el-card__body) {
  flex: 1;
  min-height: 0;
  display: flex;
  flex-direction: column;
  overflow: hidden;
}
.sample-list-inner {
  flex: 1;
  min-height: 0;
  display: flex;
  flex-direction: column;
  overflow: hidden;
}
.sample-scroll-wrap {
  flex: 1;
  min-height: 0;
  overflow: hidden;
}
.sample-list-scrollbar {
  height: 100%;
}
.sample-list-scrollbar :deep(.el-scrollbar__wrap) {
  max-height: none !important;
}
.sample-pager {
  flex-shrink: 0;
}
.review-panel-scroll {
  flex: 1;
  min-height: 0;
  overflow-y: auto;
  overflow-x: hidden;
  padding-right: 6px;
  position: relative;
}
.toolbar {
  display: flex;
  gap: 8px;
  margin-bottom: 8px;
}
.sample-top {
  display: flex;
  gap: 8px;
  align-items: flex-start;
}
.s-idx {
  flex-shrink: 0;
  min-width: 22px;
  font-size: 12px;
  font-weight: 600;
  color: var(--el-text-color-secondary);
  line-height: 1.4;
  padding-top: 2px;
}
.sample-main {
  flex: 1;
  min-width: 0;
}
.sample-item {
  padding: 8px 10px;
  border-radius: 6px;
  cursor: pointer;
  border: 1px solid transparent;
}
.sample-item:hover {
  background: var(--el-fill-color-light);
}
.sample-item.active {
  border-color: var(--el-color-primary);
  background: var(--el-color-primary-light-9);
}
.sid {
  font-size: 12px;
  font-family: monospace;
  word-break: break-all;
}
.meta {
  margin-top: 4px;
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  align-items: center;
  font-size: 12px;
  color: var(--el-text-color-secondary);
}
.bad-case-tag {
  cursor: pointer;
}
.bad-case-tag:hover {
  opacity: 0.88;
}
.block {
  margin-bottom: 12px;
}
.input-display {
  min-width: 0;
  max-width: 100%;
}
.input-display .text-block {
  white-space: pre-wrap;
  line-height: 1.5;
}
.img-row {
  margin-top: 8px;
  display: flex;
  flex-direction: column;
  gap: 6px;
}
.lbl {
  font-weight: 600;
  font-size: 13px;
}
.thumb {
  max-width: 240px;
  max-height: 160px;
}
.outputs-row h4 {
  margin: 0 0 8px;
}
.out-pre {
  white-space: pre-wrap;
  font-family: inherit;
  font-size: 13px;
  line-height: 1.5;
  margin: 0;
  padding: 8px;
  background: var(--el-fill-color-light);
  border-radius: 6px;
  min-height: 80px;
}
.metrics {
  margin-top: 8px;
}
.mr4 {
  margin-right: 4px;
}
.mb4 {
  margin-bottom: 4px;
}
.mb8 {
  margin-bottom: 8px;
}
.mt8 {
  margin-top: 8px;
}
.mt16 {
  margin-top: 16px;
}
.pref-btns {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  margin-bottom: 12px;
}
.row-line {
  display: flex;
  align-items: center;
  gap: 12px;
  margin-bottom: 10px;
}
.form-block {
  max-width: 640px;
}
.hint {
  font-size: 12px;
  color: var(--el-text-color-secondary);
}
@media (max-width: 960px) {
  .review-layout-wrap {
    height: auto;
    min-height: 0;
  }
  .review-layout {
    grid-template-columns: 1fr;
    height: auto;
  }
  .sample-list,
  .review-panel {
    height: auto;
    max-height: none;
  }
  .sample-scroll-wrap {
    max-height: 360px;
  }
  .review-panel-scroll {
    max-height: 70vh;
  }
}
.filter-opt {
  display: inline-flex;
  align-items: center;
  gap: 6px;
}
.fc-all {
  color: var(--el-text-color-secondary);
}
.fc-lost {
  color: var(--el-color-danger);
}
.fc-err {
  color: var(--el-color-warning);
}
.fc-wait {
  color: var(--el-color-info);
}
.fc-bad {
  color: var(--el-color-danger);
}
.gt-text {
  margin-bottom: 8px;
}
.sample-status {
  margin-top: 8px;
  display: flex;
  flex-direction: column;
  gap: 4px;
  font-size: 12px;
  line-height: 1.35;
  color: var(--el-text-color-regular);
}
.st-line {
  display: flex;
  align-items: center;
  gap: 6px;
  flex-wrap: wrap;
}
.st-line-human {
  align-items: flex-start;
}
.filter-hit-tags {
  display: inline-flex;
  flex-wrap: wrap;
  gap: 4px;
  margin-left: 2px;
}
.hit-tag {
  margin: 0 !important;
}
.tag-with-icon {
  display: inline-flex;
  align-items: center;
  gap: 4px;
}
.tag-ic {
  font-size: 12px;
}
.st-line.muted {
  color: var(--el-text-color-placeholder);
}
.st-line .el-icon {
  flex-shrink: 0;
}
.st-ok {
  color: var(--el-color-success);
}
.st-wait {
  color: var(--el-color-info);
}
.st-llm {
  color: var(--el-color-primary);
}
.st-err-inline {
  color: var(--el-color-warning);
  margin-left: 2px;
}
.status-strip-block {
  padding-bottom: 4px;
  border-bottom: 1px solid var(--el-border-color-lighter);
  margin-bottom: 12px;
}
.detail-strip {
  margin-top: 0;
}
.ce-row {
  border-radius: 10px;
  padding: 14px 16px;
  margin-bottom: 14px;
  border: 1px solid var(--el-border-color-lighter);
}
.ce-row-title {
  margin: 0 0 10px;
  font-size: 15px;
  font-weight: 600;
}
.ce-row-title-full {
  width: 100%;
}
.ce-row--input {
  background: linear-gradient(
    145deg,
    var(--el-fill-color-lighter) 0%,
    var(--el-color-primary-light-9) 55%,
    var(--el-fill-color-blank) 100%
  );
  min-width: 0;
}
.ce-row--triple {
  background: var(--el-fill-color-blank);
  /* 为内层 shell 留出空间，避免与外层 ce-row 边框挤在一起 */
  padding-top: 12px;
  padding-bottom: 18px;
}
/* 扩大对照区：标题与三列同色块均在内层；overflow 裁剪 el-row gutter 负边距造成的背景外溢 */
.ce-triple-shell {
  margin-top: 4px;
  padding: 16px 18px 20px;
  border-radius: 10px;
  border: 1px solid var(--el-border-color);
  background: var(--el-fill-color-lighter);
  overflow: hidden;
}
.ce-triple-heading {
  margin-bottom: 14px !important;
  padding-bottom: 10px;
  border-bottom: 1px solid var(--el-border-color-lighter);
}
.ce-row--judge {
  background: var(--el-fill-color-light);
}
.triple-row {
  margin-top: 0;
}
.ce-col-inner {
  padding: 12px;
  border-radius: 8px;
  min-height: 100px;
  border: 1px solid var(--el-border-color-extra-light);
  height: 100%;
  box-sizing: border-box;
}
.ce-col-title {
  margin: 0 0 10px;
  font-size: 14px;
  font-weight: 600;
  color: var(--el-text-color-primary);
}
.ce-col--gt {
  background: rgba(103, 194, 58, 0.1);
}
.ce-col--baseline {
  background: rgba(64, 158, 255, 0.1);
}
.ce-col--finetuned {
  background: rgba(230, 162, 60, 0.12);
}
.ce-col-inner :deep(.out-pre) {
  background: rgba(255, 255, 255, 0.65);
}
.hr-item {
  display: flex;
  gap: 10px;
  align-items: flex-start;
}
.hr-idx {
  flex-shrink: 0;
  font-weight: 700;
  color: var(--el-color-primary);
  min-width: 1.5em;
}
.hr-body {
  flex: 1;
  min-width: 0;
}
.ce-block-human {
  border: 1px solid var(--el-border-color);
  border-radius: 10px;
  padding: 14px 16px 16px;
  background: var(--el-fill-color-blank);
  margin-bottom: 14px;
}
.ce-block-human > h4 {
  margin-top: 0;
}
</style>

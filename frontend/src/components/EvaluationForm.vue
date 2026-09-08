<template>
  <el-form ref="formRef" :model="form" :rules="rules" label-width="140px" class="evaluation-form">
    <template v-if="!initialTarget">
      <el-form-item label="评估目标" prop="target_type">
        <el-radio-group v-model="form.target_type" @change="onTargetTypeChange">
          <el-radio label="model">微调模型</el-radio>
          <el-radio label="checkpoint">任务 Checkpoint</el-radio>
        </el-radio-group>
      </el-form-item>
      <el-form-item v-if="form.target_type === 'model'" label="选择模型" prop="model_id">
        <el-select v-model="form.model_id" placeholder="选择微调模型" filterable style="width: 100%">
          <el-option
            v-for="m in modelOptions"
            :key="m.id"
            :label="`${m.name} (${m.version})${m.deployed ? ' · 已部署' : ' · 未部署'}`"
            :value="m.id"
          />
        </el-select>
      </el-form-item>
      <el-alert
        v-if="form.target_type === 'checkpoint'"
        type="warning"
        :closable="false"
        show-icon
        title="真实推理暂不支持直接加载 Checkpoint。请部署该任务产出的微调模型后，以「微调模型」为目标评估。"
        style="margin-bottom: 12px"
      />
      <template v-if="form.target_type === 'checkpoint'">
        <el-form-item label="任务" prop="task_id">
          <el-select v-model="form.task_id" placeholder="选择任务" filterable style="width: 100%" @change="onTaskChange">
            <el-option v-for="t in taskOptions" :key="t.id" :label="`#${t.id} ${t.name}`" :value="t.id" />
          </el-select>
        </el-form-item>
        <el-form-item v-if="form.task_id" label="Checkpoint 步数" prop="checkpoint_step">
          <el-select v-model="form.checkpoint_step" placeholder="选择步数" style="width: 100%">
            <el-option
              v-for="s in checkpointSteps"
              :key="s"
              :label="`Step ${s}${s === bestCheckpointStep ? '（最佳 eval）' : ''}`"
              :value="s"
            />
          </el-select>
        </el-form-item>
      </template>
    </template>
    <template v-else>
      <el-form-item label="评估目标">
        <span class="readonly-target">
          <template v-if="initialTarget.target_type === 'model'">
            微调模型：{{ modelOptions.find(m => m.id === initialTarget.model_id)?.name || `#${initialTarget.model_id}` }}
          </template>
          <template v-else>
            任务 #{{ initialTarget.task_id }} · checkpoint-{{ initialTarget.checkpoint_step }}
          </template>
        </span>
      </el-form-item>
      <el-alert
        v-if="initialTarget.target_type === 'checkpoint'"
        type="warning"
        :closable="false"
        show-icon
        title="真实推理暂不支持直接加载 Checkpoint。请部署该任务产出的微调模型后，以「微调模型」为目标评估。"
        style="margin-bottom: 12px"
      />
    </template>

    <el-form-item label="评估集" prop="dataset_id">
      <el-select v-model="form.dataset_id" placeholder="选择数据集" filterable style="width: 100%">
        <el-option v-for="d in datasetOptions" :key="d.id" :label="d.name" :value="d.id" />
      </el-select>
    </el-form-item>
    <el-form-item label="任务名称（可选）">
      <el-input v-model="form.name" placeholder="留空则自动生成" clearable />
    </el-form-item>

    <el-divider content-position="left">评估数据</el-divider>
    <el-form-item label="Prompt 字段">
      <el-input v-model="form.eval_config.prompt_field" placeholder="instruction" />
    </el-form-item>
    <el-form-item label="答案字段">
      <el-input v-model="form.eval_config.target_field" placeholder="output" />
    </el-form-item>
    <el-form-item label="最大样本数">
      <el-input-number v-model="form.eval_config.max_eval_samples" :min="0" :max="100000" placeholder="0=全量" style="width: 100%" />
    </el-form-item>
    <el-form-item label="Batch 大小">
      <el-input-number v-model="form.eval_config.batch_size" :min="1" :max="64" style="width: 100%" />
    </el-form-item>

    <el-divider content-position="left">指标</el-divider>
    <el-form-item label="计算指标">
      <el-checkbox-group v-model="form.eval_config.metrics">
        <el-checkbox value="bleu">BLEU</el-checkbox>
        <el-checkbox value="rouge">ROUGE</el-checkbox>
        <el-checkbox value="accuracy">准确率</el-checkbox>
        <el-checkbox value="exact_match">Exact Match</el-checkbox>
        <el-checkbox value="length_ratio">长度比</el-checkbox>
      </el-checkbox-group>
    </el-form-item>

    <el-divider content-position="left">生成参数</el-divider>
    <el-form-item label="max_new_tokens">
      <el-input-number v-model="form.eval_config.max_new_tokens" :min="1" :max="4096" style="width: 100%" />
    </el-form-item>
    <el-form-item label="temperature">
      <el-input-number v-model="form.eval_config.temperature" :min="0" :max="2" :step="0.1" style="width: 100%" />
    </el-form-item>
    <el-form-item label="top_p">
      <el-input-number v-model="form.eval_config.top_p" :min="0" :max="1" :step="0.05" style="width: 100%" />
    </el-form-item>
    <el-form-item label="保存预测结果">
      <el-switch v-model="form.eval_config.save_predictions" />
    </el-form-item>
  </el-form>
</template>

<script setup>
import { ref, reactive, watch, onMounted, computed } from 'vue'
import { evaluationsApi, datasetsApi, modelsApi, tasksApi } from '@/api'

const props = defineProps({
  initialTarget: {
    type: Object,
    default: null
  },
  modelOptions: { type: Array, default: () => [] },
  taskOptions: { type: Array, default: () => [] },
  datasetOptions: { type: Array, default: () => [] },
  checkpointSteps: { type: Array, default: () => [] },
  bestCheckpointStep: { type: Number, default: null }
})

const emit = defineEmits(['submit', 'task-change'])

const formRef = ref()
const form = reactive({
  target_type: 'model',
  model_id: null,
  task_id: null,
  checkpoint_step: null,
  dataset_id: null,
  name: '',
  eval_config: {
    prompt_field: 'instruction',
    target_field: 'output',
    max_eval_samples: 0,
    sample_seed: 42,
    batch_size: 8,
    metrics: ['bleu', 'rouge', 'accuracy', 'exact_match', 'length_ratio'],
    max_new_tokens: 512,
    temperature: 0.7,
    top_p: 1,
    save_predictions: true
  }
})

const rules = computed(() => {
  const r = {
    dataset_id: [{ required: true, message: '请选择评估集', trigger: 'change' }]
  }
  if (!props.initialTarget) {
    if (form.target_type === 'model') {
      r.model_id = [{ required: true, message: '请选择微调模型', trigger: 'change' }]
    } else {
      r.task_id = [{ required: true, message: '请选择任务', trigger: 'change' }]
      r.checkpoint_step = [{ required: true, message: '请选择 Checkpoint 步数', trigger: 'change' }]
    }
  }
  return r
})

watch(() => props.initialTarget, (v) => {
  if (v) {
    form.target_type = v.target_type
    form.model_id = v.model_id ?? null
    form.task_id = v.task_id ?? null
    form.checkpoint_step = v.checkpoint_step ?? null
  }
}, { immediate: true })

function onTargetTypeChange() {
  form.model_id = null
  form.task_id = null
  form.checkpoint_step = null
}

function onTaskChange() {
  form.checkpoint_step = null
  emit('task-change', form.task_id)
}

function getPayload() {
  const payload = {
    target_type: form.target_type,
    dataset_id: form.dataset_id,
    name: form.name || undefined,
    eval_config: { ...form.eval_config }
  }
  if (props.initialTarget) {
    payload.target_type = props.initialTarget.target_type
    payload.model_id = props.initialTarget.model_id ?? null
    payload.task_id = props.initialTarget.task_id ?? null
    payload.checkpoint_step = props.initialTarget.checkpoint_step ?? null
  } else {
    payload.model_id = form.target_type === 'model' ? form.model_id : null
    payload.task_id = form.target_type === 'checkpoint' ? form.task_id : null
    payload.checkpoint_step = form.target_type === 'checkpoint' ? form.checkpoint_step : null
  }
  return payload
}

async function validateAndSubmit() {
  await formRef.value.validate()
  emit('submit', getPayload())
}

defineExpose({ validateAndSubmit, getPayload })
</script>

<style scoped>
.evaluation-form { max-width: 560px; }
.readonly-target { color: var(--el-text-color-regular); }
</style>

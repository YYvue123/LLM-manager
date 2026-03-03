# 模型评估功能设计

## 1. 概述

在**已完成的微调模型**或**任务的某个 checkpoint** 上，选择**评估集（测试集）**，运行一次离线评估，产出 BLEU/ROUGE/准确率等指标报告，并支持查看样本级预测对比。

---

## 2. 评估目标（在什么上评估）

支持两种目标，用户必须二选一：

| 类型 | 含义 | 后端标识 | 路径解析 |
|------|------|----------|----------|
| **微调模型** | 任务完成后产出的最终模型（adapter 合并或 task 根目录） | `target_type=model`, `model_id` | `FinetunedModel.path` 或 `MODELS_DIR/task_{task_id}` |
| **任务 Checkpoint** | 某次训练任务下指定步数的 checkpoint | `target_type=checkpoint`, `task_id`, `checkpoint_step` | `MODELS_DIR/task_{task_id}/checkpoint-{step}` |

- 微调模型：来自 `finetuned_models` 表，对应一条记录，可能有 `task_id`，路径为任务产出目录或自定义 path。
- Checkpoint：来自任务详情中的 `checkpoint_steps` 列表 + 用户选择的步数；若任务未完成或该步数未保存则不可选。

前端需支持：
- **入口 A**：在「微调模型」列表/详情页 →「发起评估」，目标固定为当前模型。
- **入口 B**：在「任务」详情页 →「对 Checkpoint 评估」，选择步数（下拉为 `checkpoint_steps`），目标为该任务的 checkpoint-{step}。
- **入口 C**（可选）：独立「模型评估」页，第一步选择「评估目标」：选择「微调模型」并选 model_id，或选择「任务 + Checkpoint」并选 task_id + checkpoint_step。

---

## 3. 评估数据

- **评估集**：从现有「数据集」中选一个（`dataset_id`），与训练用数据集格式一致（如 jsonl 每行一条样本）。
- **字段映射**（评估时从每条样本取哪些键作为输入/标签）：
  - `prompt_field`：拼成模型输入的字段，支持模板。常见：`instruction`、`input`、或组合如 `instruction + "\n" + input`。默认 `instruction`，若为空则用 `input`。
  - `target_field`：标准答案所在字段，用于算 BLEU/ROUGE/准确率等。默认 `output`。
  - 若数据集为多列（如 instruction/input/output），可配置为：prompt 用 instruction+input，target 用 output。
- **最大样本数**：`max_eval_samples`（默认 0 表示全量），避免评估集过大时超时；子集可随机采样（见下方 seed）。

---

## 4. 评估参数（尽量全）

### 4.1 指标类（metrics）

| 参数 key | 说明 | 类型/可选值 | 默认 |
|----------|------|-------------|------|
| `metrics` | 要计算的指标列表 | 多选数组 | `["bleu","rouge","accuracy"]` |
| 可选指标 | | | |
| `bleu` | BLEU 1~4 / 平滑 | 开关 + 可选 smooth | 开，smooth 默认 0.1 |
| `rouge` | ROUGE-1/2/L | 开关 + 选 which: ["rouge1","rouge2","rougeL"] | 全开 |
| `bertscore` | BERTScore (F1) | 开关 + 可选 model | 关，model 默认 bert-base-chinese 或可配置 |
| `exact_match` | 严格字符串完全匹配率 | 开关 | 开 |
| `accuracy` | 分类/匹配准确率（可配是否忽略大小写/空格） | 开关 + normalize 选项 | 开 |
| `perplexity` | 在评估集上的困惑度（需模型 forward） | 开关 | 关（耗资源） |
| `length_ratio` | 生成长度与参考长度比（均值/标准差） | 开关 | 开（辅助） |

扩展时可加：F1（序列标注）、自定义 regex 匹配率等。

### 4.2 生成/解码参数（inference 时用）

| 参数 key | 说明 | 类型/范围 | 默认 |
|----------|------|-----------|------|
| `max_new_tokens` | 最大生成 token 数 | int, 1~4096 | 512 |
| `temperature` | 采样温度，0 表示贪婪 | float, 0~2 | 0.7 |
| `top_p` | nucleus sampling | float, 0~1 | 1.0 |
| `top_k` | top-k sampling | int, 0 表示不限制 | 0 |
| `do_sample` | 是否采样（否则 greedy） | bool | true（当 temperature>0） |
| `num_beams` | beam search 宽度，1 即非 beam | int, 1~16 | 1 |
| `repetition_penalty` | 重复惩罚 | float, 1.0~2.0 | 1.1 |
| `length_penalty` | 长度惩罚（beam 时） | float | 1.0 |
| `eos_token_id` | 结束符 id（可选） | int/null | null |
| `pad_token_id` | padding id（可选） | int/null | null |

### 4.3 数据与运行

| 参数 key | 说明 | 类型/范围 | 默认 |
|----------|------|-----------|------|
| `dataset_id` | 评估集 ID | int, 必填 | - |
| `prompt_field` | 样本中拼成 prompt 的字段名，多个用逗号或 JSON 数组 | string/array | "instruction" |
| `target_field` | 标准答案字段名 | string | "output" |
| `max_eval_samples` | 最多评估条数，0=全量 | int, 0~100000 | 0 |
| `sample_seed` | 子集随机种子 | int | 42 |
| `batch_size` | 推理 batch 大小 | int, 1~64 | 8 |
| `device` | 设备：cuda/cpu/cuda:0 | string | "cuda" |
| `seed` | 全局随机种子 | int | 42 |

### 4.4 高级/可选

| 参数 key | 说明 | 默认 |
|----------|------|------|
| `prompt_template` | 完整 prompt 模板，如 "问：{instruction}\n答："，覆盖 prompt_field 时使用 | 空则用 prompt_field 拼 |
| `strip_target` | 评估前是否 strip 预测与参考 | true |
| `lowercase` | 算部分指标时是否转小写 | false |
| `chinese_tokenize` | 中文 BLEU/ROUGE 是否按字或 jieba 分 | 可选，默认按字 |
| `save_predictions` | 是否保存每条样本的 model_output 到报告 | true |

---

## 5. 后端设计

### 5.1 数据模型

新增表 `model_evaluations`（或 `evaluation_runs`）：

| 字段 | 类型 | 说明 |
|------|------|------|
| id | int PK | 主键 |
| created_by | int nullable | 发起人 user_id |
| name | varchar(255) | 评估任务名称（可自动生成：模型名/任务名 + checkpoint-步数 + 数据集名 + 时间戳） |
| target_type | varchar(32) | `model` \| `checkpoint` |
| model_id | int nullable | 当 target_type=model 时必填 |
| task_id | int nullable | 当 target_type=checkpoint 时必填 |
| checkpoint_step | int nullable | 当 target_type=checkpoint 时必填 |
| dataset_id | int | 评估集 ID |
| status | varchar(32) | pending \| running \| completed \| failed |
| progress | float | 0~100 |
| eval_config | text | JSON：上述全部评估参数（metrics、生成参数、字段映射等） |
| report | text | JSON：汇总指标（bleu、rouge1/2/L、accuracy、exact_match、perplexity 等） |
| sample_results | text nullable | JSON：每条样本的 input_snippet、reference、prediction、可选 score；仅当 save_predictions 为 true 时存 |
| error_message | varchar(500) | 失败原因 |
| started_at | datetime nullable | 开始时间 |
| finished_at | datetime nullable | 结束时间 |
| created_at | datetime | 创建时间 |

### 5.2 API 设计

- **POST /api/evaluations**  
  - 权限：`model:evaluate`  
  - Body：评估目标（model_id 或 task_id+checkpoint_step）、dataset_id、eval_config（含 metrics、生成参数、字段映射、max_eval_samples 等）。  
  - 返回：`{ id, name, status: "pending" }`。  
  - 逻辑：校验目标存在且可读、数据集存在；写入 `model_evaluations`；异步启动评估任务（或入队）。

- **GET /api/evaluations**  
  - 权限：`model:evaluate` 或 `model:view`（建议 evaluate 才能列表，或列表仅能看到自己发起的）  
  - Query：page, page_size, model_id, task_id, status, created_by。  
  - 返回：分页列表，每项含 id, name, target_type, model_id, task_id, checkpoint_step, dataset_id, status, progress, report 摘要, created_at。

- **GET /api/evaluations/{id}**  
  - 权限：`model:evaluate` 或 `model:view`  
  - 返回：详情 + 完整 report + 可选 sample_results（可分页或限制条数）。

- **POST /api/evaluations/{id}/stop**  
  - 权限：`model:evaluate`  
  - 逻辑：若 status=running 则标记为 cancelled/failed，停止后台任务。

- **GET /api/models/{model_id}/evaluations**（可选）  
  - 仅列出该模型相关的评估记录，便于模型详情页展示「历史评估」。

- **GET /api/tasks/{task_id}/checkpoints**（若尚无）  
  - 返回该任务的 checkpoint_steps 列表 + best_checkpoint_step，供前端下拉选择。

评估执行层（Python）可抽象为：根据 target_type 解析出「模型加载路径」（微调模型目录或 checkpoint 目录），加载模型/adapter，读取 dataset 的 file_path，按 eval_config 做 batch 推理，再根据 metrics 列表调用 BLEU/ROUGE/accuracy 等计算，写回 report 与 sample_results。

---

## 6. 前端设计

### 6.1 路由与权限

- 新增路由：`/evaluations`（模型评估列表），`meta.permission = "model:evaluate"`。
- 可选：`/evaluations/create` 为独立创建页（目标选择 + 数据集 + 参数）；或只在模型详情/任务详情内嵌「发起评估」弹窗。

### 6.2 入口与流程

1. **微调模型详情页**  
   - 按钮「发起评估」`v-if="userStore.hasPermission('model:evaluate')"`。  
   - 点击后打开抽屉/弹窗：评估集（dataset 下拉）、评估参数表单（指标、生成参数、字段映射、max_eval_samples 等），提交后 POST /api/evaluations（target_type=model, model_id=当前模型）。

2. **任务详情页**  
   - 在 checkpoint 区域增加「对 Checkpoint 评估」：先选步数（下拉 checkpoint_steps），再「发起评估」打开同上弹窗，提交时 target_type=checkpoint, task_id, checkpoint_step。

3. **独立「模型评估」页**（可选）  
   - 第一步：选择评估目标 — 单选「微调模型」并选 model_id，或「任务 Checkpoint」并选 task_id + checkpoint_step。  
   - 第二步：选择评估集 + 填写参数，同上面弹窗。  
   - 列表展示历史评估，支持筛选、点进详情看报告。

### 6.3 评估参数表单

- 分组展示：**评估目标**（只读或选择）、**评估数据**（dataset、prompt_field、target_field、max_eval_samples、sample_seed）、**指标**（多选 metrics + 各指标子选项）、**生成参数**（max_new_tokens、temperature、top_p、do_sample、num_beams 等）、**运行**（batch_size、device、seed）、**高级**（prompt_template、strip_target、chinese_tokenize、save_predictions）。  
- 提供「默认值」按钮，恢复推荐配置。

### 6.4 报告展示

- **汇总**：卡片展示 BLEU、ROUGE-1/2/L、准确率、Exact Match、长度比等。  
- **样本级**（若 save_predictions）：表格或折叠列表，列：序号、输入摘要、参考、模型预测、可选单项得分；支持导出 CSV。

---

## 7. 权限与工作流（按你现有规范）

- **permissions.json**：新增  
  `{"resource":"model","action":"evaluate","name":"模型评估"}`

- **permission_loader.py**：在 `ACTION_NAMES` 中增加  
  `"evaluate": "模型评估"`

- **rbac.py**：在 `RESEARCHER_PERMISSIONS` 中加入 `model:evaluate`；`VIEWER_PERMISSIONS` 是否可看列表/报告可按需（例如仅 list/view 报告，不 create/stop）。

- **后端 API**：所有评估相关接口使用 `require_permission("model:evaluate")`（列表/详情若希望只读角色能看，可单独用 `model:view` 或与 evaluate 二选一）。

- 前端：按钮与路由按 `model:evaluate` 控制；运行 `npm run collect-permissions` 更新 discovered。

---

## 8. 评估执行实现要点（不写具体代码，仅设计）

- **目标路径解析**：  
  - model：`FinetunedModel.path` 若为空则用 `MODELS_DIR/task_{task_id}`（需 task_id 存在）。  
  - checkpoint：`MODELS_DIR/task_{task_id}/checkpoint-{step}`，校验目录存在。

- **数据读取**：从 `Dataset.file_path` 读 jsonl/json，按 prompt_field/target_field 取列；若 max_eval_samples>0 则 random.sample(seed=sample_seed)。

- **推理**：按 batch_size 组 batch，调用模型 generate（使用 eval_config 中的生成参数），解码为文本。

- **指标计算**：  
  - BLEU/ROUGE：可用 nltk、rouge-score、jieba（中文）；  
  - BERTScore：bert-score 库；  
  - accuracy/exact_match：自定义比较（可选 normalize、strip、lowercase）。  
  结果写入 `report` JSON。

- **异步**：评估任务在后台线程或 Celery/队列中执行，通过 `db_update_callback` 或轮询更新 progress、status、report、finished_at。

---

## 9. 小结

- **评估目标**：二选一 — 微调模型（model_id）或 任务+Checkpoint（task_id + checkpoint_step）。  
- **评估数据**：选择数据集 + 配置 prompt/target 字段 + 可选最大样本数与种子。  
- **评估参数**：指标（BLEU/ROUGE/准确率/EM/BERTScore/perplexity 等）、生成参数（max_new_tokens、temperature、top_p、beam 等）、运行参数（batch_size、device、seed）。  
- **后端**：新表 `model_evaluations`，API 创建/列表/详情/停止，权限 `model:evaluate`。  
- **前端**：模型详情 + 任务详情双入口，可选独立评估列表页；表单参数尽量全；报告展示汇总指标 + 样本级预测。

按此设计即可实现「在已完成的微调模型或任意 checkpoint 上选评估集跑评估并看报告」的完整流程，且评估参数覆盖面广，便于后续扩展更多指标与解码策略。

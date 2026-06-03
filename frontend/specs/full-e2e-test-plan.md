# LLM 微调平台全量 Playwright E2E 测试计划

## Application Overview

面向 Vue + Element Plus 前端与 FastAPI 后端的 LLM 微调管理平台，覆盖默认管理员 admin/admin123、RBAC 权限、数据集、基础模型、训练任务、实验分组、微调模型、模型评估、人工对比评估、调度、算力节点、用户/角色/通知/审计与系统监控。前置条件：后端运行在 http://localhost:8000，前端运行在 http://localhost:5173；首次启动已执行 seed_db，存在默认管理员、示例基础模型、本地算力节点、演示多模态对比评估数据；测试从干净浏览器上下文开始，使用独立命名的测试数据并在用例内清理。

## Test Scenarios

### 1. 认证、会话与全局导航

**Seed:** `e2e/seed.spec.ts`

#### 1.1. 管理员登录成功并跳转仪表盘

**File:** `e2e/auth-session.spec.js`

**Steps:**
  1. 打开 /login，输入用户名 admin、密码 admin123，保持“记住我”默认勾选后点击登录。
    - expect: 页面跳转到 /dashboard。
    - expect: 主布局、侧边栏、用户名 admin 可见。
    - expect: localStorage 中存在登录 token，sessionStorage 不作为主存储。

#### 1.2. 错误凭据登录失败

**File:** `e2e/auth-session.spec.js`

**Steps:**
  1. 打开 /login，输入 admin 与错误密码，点击登录。
    - expect: 仍停留在 /login。
    - expect: 显示登录失败提示。
    - expect: 不写入 token，主布局不可见。

#### 1.3. 未登录访问受保护路由会带 redirect 返回登录页

**File:** `e2e/auth-session.spec.js`

**Steps:**
  1. 在空上下文直接访问 /datasets。
    - expect: URL 为 /login?redirect=/datasets。
    - expect: 登录框可见。

#### 1.4. 未勾选记住我时使用 sessionStorage 会话

**File:** `e2e/auth-session.spec.js`

**Steps:**
  1. 打开 /login，取消“记住我”，输入 admin/admin123 并登录。
    - expect: 登录成功进入 /dashboard。
    - expect: sessionStorage 中存在 token。
    - expect: localStorage 中没有本次登录 token。

#### 1.5. 登录用户访问 /login 自动回到仪表盘并可退出

**File:** `e2e/auth-session.spec.js`

**Steps:**
  1. 登录后访问 /login，然后点击右上角用户菜单并选择退出。
    - expect: 访问 /login 时自动跳转 /dashboard。
    - expect: 退出后跳转 /login。
    - expect: token 被清理，再访问 /dashboard 会回到登录页。

#### 1.6. 所有主菜单页面加载健康且无 4xx/5xx API 响应

**File:** `e2e/navigation.spec.js`

**Steps:**
  1. 管理员登录后依次访问 /dashboard、/datasets、/base-models、/tasks、/experiments、/models、/evaluations、/comparative-eval、/capabilities、/scenarios、/schedule、/compute-nodes、/system-monitor、/notifications、/permissions、/audit、/profile、/users。
    - expect: 每个页面显示主布局和对应表格、卡片或表单内容。
    - expect: 页面标题按“页面名称 - LLM 微调平台”更新。
    - expect: 没有控制台错误，没有 /api/ 请求返回 400 及以上状态。

#### 1.7. 未知路由显示 404 并可返回首页

**File:** `e2e/navigation.spec.js`

**Steps:**
  1. 登录后访问 /not-a-real-page，点击返回首页按钮。
    - expect: 显示页面不存在视图。
    - expect: 点击后跳转 /dashboard。

### 2. RBAC 权限与角色可见性

**Seed:** `e2e/seed.spec.ts`

#### 2.1. 管理员拥有全部菜单和管理操作入口

**File:** `e2e/rbac.spec.js`

**Steps:**
  1. 以 admin 登录，打开侧边栏和各管理页面。
    - expect: 权限、用户、通知、审计、系统监控菜单可见。
    - expect: 新增、编辑、删除、部署、推理测试、发起评估等有权限按钮按业务页面出现。

#### 2.2. 创建研究员用户并验证数据范围与操作权限

**File:** `e2e/rbac.spec.js`

**Steps:**
  1. 管理员在 /users 新增 researcher 用户，退出后用该用户登录，访问数据集、任务、模型页面。
    - expect: 研究员能看到数据集、任务、模型等业务页面。
    - expect: 研究员可看到创建类按钮。
    - expect: 用户只能看到按数据范围允许的数据，不能访问通知管理等管理员专属页面。

#### 2.3. 创建访客用户并验证只读限制

**File:** `e2e/rbac.spec.js`

**Steps:**
  1. 管理员新增 viewer 用户，退出后以 viewer 登录，访问数据集、基础模型、任务、模型、算力节点页面。
    - expect: 列表和详情类入口可见。
    - expect: 新增、编辑、删除、停止、部署、推理、评估等写操作按钮不可见。
    - expect: 直接访问无权限路由会被重定向到 /dashboard。

#### 2.4. 角色权限配置对菜单和按钮即时生效

**File:** `e2e/rbac.spec.js`

**Steps:**
  1. 管理员打开 /permissions，选择 viewer，清空 model:evaluate 后保存；以 viewer 登录并访问模型与评估页面。
    - expect: 自动化模型评估菜单或入口不可见。
    - expect: 直接访问 /evaluations 被重定向到 /dashboard。
    - expect: 恢复权限后入口再次可用。

#### 2.5. 管理员角色不可编辑

**File:** `e2e/rbac.spec.js`

**Steps:**
  1. 管理员打开 /permissions 并选择 admin 角色。
    - expect: 保存、全选、清空、仅读权限等更改控件禁用或不产生变更。
    - expect: admin 权限列表保持全选状态。

### 3. 仪表盘、系统监控与审计

**Seed:** `e2e/seed.spec.ts`

#### 3.1. 仪表盘统计与图表加载

**File:** `e2e/observability.spec.js`

**Steps:**
  1. 管理员登录后访问 /dashboard，等待网络空闲。
    - expect: 任务数、运行中、数据集、微调模型总数等指标卡可见。
    - expect: 任务趋势和 GPU 使用图表容器渲染。
    - expect: 刷新页面后指标仍可加载。

#### 3.2. 系统监控自动刷新和手动刷新

**File:** `e2e/observability.spec.js`

**Steps:**
  1. 访问 /system-monitor，记录 CPU/内存/磁盘/进程等信息，点击刷新按钮并等待。
    - expect: 系统信息、资源卡、磁盘与进程列表可见。
    - expect: 刷新按钮出现 loading 后恢复。
    - expect: 页面没有重复定时器导致的异常请求风暴。

#### 3.3. 操作审计按资源、操作人和时间筛选

**File:** `e2e/observability.spec.js`

**Steps:**
  1. 先执行一次可审计动作，例如登录或创建再删除测试数据；打开 /audit，按资源 auth/dataset/task/model、操作人 admin、日期范围查询。
    - expect: 审计列表返回匹配记录。
    - expect: 资源与动作显示中文标签。
    - expect: 重置或切换条件后分页和结果同步更新。

### 4. 数据集管理

**Seed:** `e2e/seed.spec.ts`

#### 4.1. 上传合法 JSONL 数据集并查看详情预览

**File:** `e2e/datasets.spec.js`

**Steps:**
  1. 登录后访问 /datasets，点击上传数据集，选择测试 JSONL 文件，填写名称和描述并提交。
    - expect: 上传进度正常显示并完成。
    - expect: 列表出现新数据集，显示样本数、创建人、创建时间。
    - expect: 打开详情后能看到文件信息和样本预览。

#### 4.2. 上传表单必填和非法文件校验

**File:** `e2e/datasets.spec.js`

**Steps:**
  1. 打开上传弹窗，不选择文件直接提交；再选择不支持格式或空文件提交。
    - expect: 前端或后端返回明确错误提示。
    - expect: 弹窗不应误关闭。
    - expect: 列表不新增无效数据。

#### 4.3. 数据集列表筛选、排序、分页与点击查询模式

**File:** `e2e/datasets.spec.js`

**Steps:**
  1. 在 /datasets 输入名称、版本、样本数范围、创建人和创建时间范围，先不点击查询，再点击查询，切换排序和分页。
    - expect: 输入筛选条件时不立即触发新的列表请求。
    - expect: 点击查询后请求参数包含筛选条件。
    - expect: 排序、分页结果稳定且保留当前查询条件。

#### 4.4. 下载数据集文件

**File:** `e2e/datasets.spec.js`

**Steps:**
  1. 在数据集列表点击某条数据集的下载入口。
    - expect: 触发文件下载请求。
    - expect: 下载文件名和内容类型合理。
    - expect: 无权限用户看不到或无法触发下载入口。

#### 4.5. 单条删除与批量删除数据集

**File:** `e2e/datasets.spec.js`

**Steps:**
  1. 创建两条测试数据集，分别执行单条删除和勾选批量删除。
    - expect: 删除前出现确认提示。
    - expect: 确认后列表移除对应记录。
    - expect: 取消确认不会删除。
    - expect: 审计中记录 dataset delete 或 batch_delete。

#### 4.6. 多模态数据集媒体预览鉴权加载

**File:** `e2e/datasets.spec.js`

**Steps:**
  1. 打开种子多模态对比评估数据集详情或相关对比评估样本，查看图片/音频/视频媒体块并打开弹窗。
    - expect: 媒体通过 /api/datasets/{id}/media/... 加载。
    - expect: 有效 token 下可播放或显示。
    - expect: 无 token 直接请求媒体返回鉴权错误。

### 5. 基础模型、能力分类与业务场景

**Seed:** `e2e/seed.spec.ts`

#### 5.1. 能力分类 CRUD 与重复 Code 校验

**File:** `e2e/base-models-taxonomy.spec.js`

**Steps:**
  1. 访问 /capabilities，新增测试能力 code/name/description/sort_order，查看详情，编辑名称，再尝试新增重复 code，最后删除。
    - expect: 新增、详情、编辑、删除流程成功。
    - expect: 重复 code 显示错误且不新增。
    - expect: 删除前有确认提示。

#### 5.2. 业务场景 CRUD 与重复 Code 校验

**File:** `e2e/base-models-taxonomy.spec.js`

**Steps:**
  1. 访问 /scenarios，新增、查看、编辑、重复 code 失败、删除测试场景。
    - expect: 流程与能力分类一致。
    - expect: 排序字段影响列表展示顺序或请求参数合理。

#### 5.3. 新增基础模型并绑定能力/场景标签

**File:** `e2e/base-models-taxonomy.spec.js`

**Steps:**
  1. 访问 /base-models，新增基础模型，填写名称、来源路径、版本、大小、显存、量化类型、硬件类型、能力标签和场景标签。
    - expect: 新增成功后列表出现记录。
    - expect: 详情显示全部元数据和标签。
    - expect: 创建人显示为当前用户。

#### 5.4. 基础模型表单边界与删除

**File:** `e2e/base-models-taxonomy.spec.js`

**Steps:**
  1. 打开基础模型新增/编辑表单，提交空名称、负数大小/显存、超长描述；随后删除测试基础模型。
    - expect: 必填和数值边界有校验提示。
    - expect: 非法值不会提交。
    - expect: 删除成功后列表不再显示该模型。

#### 5.5. 基础模型查询、排序、详情

**File:** `e2e/base-models-taxonomy.spec.js`

**Steps:**
  1. 按名称、来源、硬件类型、量化类型和标签筛选基础模型，切换排序并打开详情。
    - expect: 点击查询后列表按条件刷新。
    - expect: 排序请求和 UI 状态一致。
    - expect: 详情弹窗内容与列表记录一致。

### 6. 训练任务、实验分组与任务模板

**Seed:** `e2e/seed.spec.ts`

#### 6.1. 创建基础模型训练任务并生成脚本命令

**File:** `e2e/tasks-training.spec.js`

**Steps:**
  1. 准备至少一个基础模型和数据集，访问 /tasks，点击创建训练任务，选择训练源为基础模型，填写任务名、数据集、GPU 数量、训练参数，提交。
    - expect: 任务创建成功并出现在列表。
    - expect: 状态进入 pending/running/completed 之一。
    - expect: 打开查看命令弹窗时显示包含 model_path、dataset_path、output_dir、seed 等参数的训练脚本。

#### 6.2. 继续微调任务创建

**File:** `e2e/tasks-training.spec.js`

**Steps:**
  1. 在存在微调模型时创建训练任务，训练源选择微调模型，选择数据集和算力节点，提交。
    - expect: source_type 为 finetuned 的任务创建成功。
    - expect: 任务详情显示源模型、数据集、验证集、分配节点和训练参数。

#### 6.3. 训练参数预设、QLoRA 与显存/时间预估

**File:** `e2e/tasks-training.spec.js`

**Steps:**
  1. 打开创建任务弹窗，分别切换 LoRA 默认、全量微调、轻量微调、QLoRA 4bit/8bit 等预设，修改 GPU 数量和 batch 参数。
    - expect: 表单参数随预设填充。
    - expect: 显存和时间预估随关键参数变化更新。
    - expect: 非法范围如负 learning_rate、超大 seed、无效 eval_steps 被校验。

#### 6.4. 创建任务时保存为模板并从模板复用

**File:** `e2e/tasks-training.spec.js`

**Steps:**
  1. 在创建任务弹窗填写配置，点击保存为模板，填写模板名称；重新打开创建任务并选择该模板。
    - expect: 模板保存成功。
    - expect: 从模板创建时训练参数回填正确。
    - expect: 模板缺少名称时有校验提示。

#### 6.5. 任务列表筛选、排序、轮询与详情图表

**File:** `e2e/tasks-training.spec.js`

**Steps:**
  1. 访问 /tasks，按状态、GPU 数量、实验分组、创建人和创建时间筛选，点击查询；打开运行中或已完成任务详情。
    - expect: 列表按条件刷新。
    - expect: 运行中任务列表有轮询刷新但无重复请求累积。
    - expect: 详情展示进度、Loss/Eval 曲线、日志、训练时长和参数表。

#### 6.6. 停止、重试、复制与删除任务

**File:** `e2e/tasks-training.spec.js`

**Steps:**
  1. 对 running 任务点击停止；对 failed 任务点击重试；对任意任务点击复制；对测试任务点击删除并分别取消/确认。
    - expect: 停止后状态变为 stopped/cancelled 类状态并记录审计。
    - expect: 重试后生成新运行或重新进入 pending/running。
    - expect: 复制打开创建弹窗并回填原任务配置。
    - expect: 删除确认后测试任务被移除。

#### 6.7. Checkpoint 下载与从任务详情发起评估

**File:** `e2e/tasks-training.spec.js`

**Steps:**
  1. 打开有 checkpoint 的任务详情，下载 checkpoint；点击 checkpoint 旁的评估按钮，填写评估表单并提交。
    - expect: checkpoint zip 下载请求成功。
    - expect: 评估抽屉默认 target_type 为 checkpoint，task_id 与 checkpoint_step 已填入。
    - expect: 提交后跳转或列表出现新评估任务。

#### 6.8. 实验分组创建与多 run 对比

**File:** `e2e/tasks-training.spec.js`

**Steps:**
  1. 访问 /experiments，新建实验分组；创建多个任务绑定同一实验或同一数据集；回到 /experiments 查看分组任务与对比表。
    - expect: 实验分组列表显示任务数和创建信息。
    - expect: 选择实验或数据集后展示多 run 超参摘要、train/eval loss 等指标。
    - expect: 无选择时显示提示，不请求无意义对比数据。

### 7. 微调模型管理、部署与在线推理

**Seed:** `e2e/seed.spec.ts`

#### 7.1. 微调模型列表筛选、排序和详情

**File:** `e2e/models.spec.js`

**Steps:**
  1. 访问 /models，按名称、部署状态、创建人、创建时间筛选并查询，切换排序，打开某个模型详情。
    - expect: 列表展示版本、lineage、数据集、验证集、部署状态、节点和创建人。
    - expect: 详情显示训练参数、MLflow Metrics、模型文件和历史评估。
    - expect: 指标图表渲染。

#### 7.2. 编辑微调模型元数据

**File:** `e2e/models.spec.js`

**Steps:**
  1. 打开模型详情，点击编辑元数据，修改显存、量化类型、硬件类型、能力标签和场景标签并保存。
    - expect: 保存成功。
    - expect: 列表和详情同步更新。
    - expect: 无 model:edit 权限用户看不到入口。

#### 7.3. 部署模型到指定算力节点并停止部署

**File:** `e2e/models.spec.js`

**Steps:**
  1. 在模型列表或详情点击部署，选择在线算力节点提交；复制 endpoint；随后点击停止部署。
    - expect: 部署成功后状态变为已部署，显示部署节点和 endpoint。
    - expect: 停止部署后状态恢复未部署。
    - expect: 操作审计记录 model deploy/undeploy。

#### 7.4. 离线节点部署或推理返回错误提示

**File:** `e2e/models.spec.js`

**Steps:**
  1. 准备或模拟离线算力节点，将模型部署到离线节点或在节点离线后执行推理测试。
    - expect: 部署/推理失败时显示明确错误。
    - expect: 推理接口返回 503 类错误时前端不崩溃。
    - expect: 模型状态与后端一致。

#### 7.5. 在线推理测试展示路由节点

**File:** `e2e/models.spec.js`

**Steps:**
  1. 对已部署模型点击推理测试，输入 prompt 并发送。
    - expect: 按钮 loading 后展示模型回复。
    - expect: 结果显示网关路由至节点名称或节点 ID。
    - expect: 空 prompt 不允许提交。

#### 7.6. 模型文件下载与删除

**File:** `e2e/models.spec.js`

**Steps:**
  1. 在模型详情或列表下载 adapter_config.json、adapter_model.safetensors、README.md；对测试模型执行删除确认。
    - expect: 下载请求带 file 参数并成功。
    - expect: 删除前有确认提示。
    - expect: 已部署模型删除时按业务规则阻止或先停止部署后允许删除。

#### 7.7. 从模型详情发起评估

**File:** `e2e/models.spec.js`

**Steps:**
  1. 打开微调模型详情，点击发起评估，选择评估集、字段、指标和生成参数后提交。
    - expect: 评估表单 target_type 为 model 且模型已带入。
    - expect: 提交成功后创建评估任务。
    - expect: 评估列表或模型详情评估记录出现该任务。

### 8. 自动化模型评估

**Seed:** `e2e/seed.spec.ts`

#### 8.1. 从评估列表发起模型评估

**File:** `e2e/evaluations.spec.js`

**Steps:**
  1. 访问 /evaluations，点击发起评估，选择目标类型为微调模型，选择模型和评估集，填写 Prompt 字段、答案字段、最大样本数、Batch、指标、生成参数并提交。
    - expect: 必填项校验通过后创建成功。
    - expect: 列表显示新评估任务和状态。
    - expect: 运行中评估触发 2 秒轮询。

#### 8.2. 评估表单边界校验

**File:** `e2e/evaluations.spec.js`

**Steps:**
  1. 提交缺少目标、缺少评估集、最大样本数为 0、Batch 为 0、temperature 越界、未选择指标等组合。
    - expect: 每个非法组合都有明确校验提示。
    - expect: 不会发送创建请求或后端拒绝后 UI 保持可编辑。
    - expect: 已输入值不会意外丢失。

#### 8.3. 停止运行中的评估

**File:** `e2e/evaluations.spec.js`

**Steps:**
  1. 创建或定位 running 评估任务，打开详情或列表中的停止入口并确认。
    - expect: 停止接口被调用。
    - expect: 状态更新为 cancelled/stopped。
    - expect: 收到通知或审计记录符合业务。

#### 8.4. 评估报告详情展示

**File:** `e2e/evaluations.spec.js`

**Steps:**
  1. 打开 completed 评估详情页 /evaluations/{id}。
    - expect: 汇总指标 BLEU、ROUGE、准确率、Exact Match、长度比等可见。
    - expect: 样本预测表包含 prompt、reference、prediction 和指标。
    - expect: 返回列表按钮可用。

#### 8.5. 评估完成、失败或取消后通知中心更新

**File:** `e2e/evaluations.spec.js`

**Steps:**
  1. 触发一个评估完成或停止事件，点击顶部通知中心铃铛。
    - expect: 未读数量更新。
    - expect: 通知列表包含评估状态消息。
    - expect: 点击单条标记已读，点击全部已读后未读数归零。

### 9. 人工对比评估与远程 LLM 配置

**Seed:** `e2e/seed.spec.ts`

#### 9.1. 对比评估任务列表筛选、刷新和删除

**File:** `e2e/comparative-eval.spec.js`

**Steps:**
  1. 访问 /comparative-eval，按名称、状态、数据集筛选，点击筛选、重置、刷新；对测试任务点击删除并取消/确认。
    - expect: 列表显示任务状态、数据集、基线、待评估模型和进度。
    - expect: 筛选和重置请求参数正确。
    - expect: 删除确认后任务及样本不再可见。

#### 9.2. 新建远程基线对比评估任务并后台灌入

**File:** `e2e/comparative-eval.spec.js`

**Steps:**
  1. 点击新建对比评估任务，选择评估数据集，基线来源选远程，选择或填写远程配置和远程基线名称，选择待评估微调模型，填写最大样本数、Prompt 字段、参考答案字段、图片 URL 字段，启用 Mock 双路推理后创建。
    - expect: 任务先创建成功并出现在列表。
    - expect: 绑定数据集时进入灌入/推理中状态。
    - expect: 刷新后进度推进，最终进入 ready 或失败时显示 status_message。

#### 9.3. 平台内微调模型作为基线时禁止与待评估模型相同

**File:** `e2e/comparative-eval.spec.js`

**Steps:**
  1. 新建对比评估任务，基线来源选平台内微调模型，基线模型和待评估模型选择同一条记录后提交。
    - expect: 显示“基线与待评估不能选同一条微调模型记录”之类提示。
    - expect: 不会创建任务。

#### 9.4. 远程 OpenAI 兼容配置 CRUD 与连通测试

**File:** `e2e/comparative-eval.spec.js`

**Steps:**
  1. 在对比评估列表或工作台打开远程模型配置，新增配置，填写名称、Base URL、API Key、Model、额外 Header；测试连接，编辑后保存，再删除。
    - expect: 新增/编辑/删除成功。
    - expect: API Key 在列表中不明文泄露。
    - expect: 连通测试成功或失败都有清晰反馈。

#### 9.5. 工作台样本筛选、详情和多模态媒体展示

**File:** `e2e/comparative-eval.spec.js`

**Steps:**
  1. 打开 /comparative-eval/{taskId}，切换未人工、微调落败、高错误、Bad case 等筛选，选择样本，查看参考答案、基线输出、待评估输出和媒体。
    - expect: 样本列表与筛选条件匹配。
    - expect: 详情区显示同一行对照和裁判标签。
    - expect: 图片、音频、视频媒体可放大或播放。

#### 9.6. 提交人工评审

**File:** `e2e/comparative-eval.spec.js`

**Steps:**
  1. 以具备 model:eval_review 权限的用户打开工作台样本，选择 A 更好、B 更好或平局，输入评分/备注后提交。
    - expect: 提交成功后样本状态更新为已人工评审。
    - expect: 顶部汇总或报告刷新后反映人工结果。
    - expect: 无 model:eval_review 权限用户只看到只读警告，不能提交。

#### 9.7. 运行 Mock LLM 裁判、刷新汇总与导出报告

**File:** `e2e/comparative-eval.spec.js`

**Steps:**
  1. 在工作台点击运行 Mock 裁判，等待完成；点击刷新汇总；打开报告区并点击导出报告。
    - expect: 样本出现三路裁判轴结果。
    - expect: 报告展示总体胜率、分组统计、落败样本 ID。
    - expect: 导出报告触发下载或返回可保存内容。

#### 9.8. 从数据集重新灌入会清理旧结果

**File:** `e2e/comparative-eval.spec.js`

**Steps:**
  1. 进入已有对比评估工作台，打开从数据集灌入弹窗，选择新数据集/模型配置并开始灌入。
    - expect: 弹窗显示将删除旧样本、输出、裁判与评审的警示。
    - expect: 确认后旧样本被替换。
    - expect: 灌入失败时保留错误状态和可重试入口。

### 10. 模型调度、语义路由与算力节点

**Seed:** `e2e/seed.spec.ts`

#### 10.1. 能力调度候选模型筛选

**File:** `e2e/scheduling-compute.spec.js`

**Steps:**
  1. 访问 /schedule，选择能力、场景、来源（基础/微调/全部）、最大显存，点击调度。
    - expect: 返回候选模型列表。
    - expect: 已部署模型优先、显存更小优先的排序规则可验证。
    - expect: 当前 GPU 负载卡片显示。

#### 10.2. 语义路由命中规则

**File:** `e2e/scheduling-compute.spec.js`

**Steps:**
  1. 在 /schedule 的语义路由输入框输入包含规则关键词的 prompt，点击路由。
    - expect: 展示命中的场景、能力和模型链。
    - expect: 无命中时显示默认路由或无结果提示。

#### 10.3. 语义路由规则 CRUD 与模型链维护

**File:** `e2e/scheduling-compute.spec.js`

**Steps:**
  1. 新增路由规则，填写名称、关键词、建议场景、建议能力，添加多步模型链并保存；编辑、删除该规则。
    - expect: 规则列表新增并按排序展示。
    - expect: 模型链顺序和基础/微调模型类型保留。
    - expect: 删除前有确认提示。

#### 10.4. 算力节点 CRUD、详情和统计

**File:** `e2e/scheduling-compute.spec.js`

**Steps:**
  1. 访问 /compute-nodes，新增测试节点，填写名称、host、port、vendor、device_count、labels、status、capacity；打开详情和 stats；编辑状态为维护；删除测试节点。
    - expect: 节点创建后列表出现。
    - expect: 详情和统计接口加载。
    - expect: 状态变化影响列表 tag 和部署候选。
    - expect: 删除成功后列表移除。

#### 10.5. 算力节点表单边界校验

**File:** `e2e/scheduling-compute.spec.js`

**Steps:**
  1. 提交空名称、非法端口、device_count 为 0 或负数、非法 JSON capacity/labels 等。
    - expect: 表单或后端返回校验错误。
    - expect: 无效节点不被创建。
    - expect: 弹窗保持可修改。

### 11. 用户、个人中心、通知与角色管理

**Seed:** `e2e/seed.spec.ts`

#### 11.1. 用户列表查询、创建、编辑与删除

**File:** `e2e/admin-users-notifications.spec.js`

**Steps:**
  1. 管理员访问 /users，按用户名、角色、创建人、时间筛选；新增测试用户；编辑昵称/手机号/邮箱/角色；删除测试用户。
    - expect: 点击查询后列表刷新。
    - expect: 新增时用户名唯一和密码规则生效。
    - expect: 不能删除 admin 或当前登录用户。
    - expect: 删除前有确认弹窗。

#### 11.2. 普通用户只能编辑自己的资料且不能提权

**File:** `e2e/admin-users-notifications.spec.js`

**Steps:**
  1. 以 researcher 或 viewer 登录，访问 /profile 修改昵称、手机号、邮箱和头像；尝试直接请求或通过 UI 修改自己的 role。
    - expect: 个人资料保存成功。
    - expect: 头像上传后预览更新。
    - expect: role 不会被普通用户修改。

#### 11.3. 修改密码成功与失败路径

**File:** `e2e/admin-users-notifications.spec.js`

**Steps:**
  1. 在 /profile 输入错误原密码提交；再输入正确原密码、合规新密码和确认密码提交；使用新旧密码分别登录验证。
    - expect: 错误原密码显示失败提示。
    - expect: 新密码与确认密码不一致时阻止提交。
    - expect: 修改成功后旧密码失效，新密码可登录。

#### 11.4. 发送、筛选、读取和删除通知

**File:** `e2e/admin-users-notifications.spec.js`

**Steps:**
  1. 管理员访问 /notifications，创建通知，选择全员或指定用户，填写标题、内容和类型；接收用户打开通知中心标记已读；管理员筛选并删除通知。
    - expect: 通知创建成功，目标用户可见。
    - expect: 未读数量准确变化。
    - expect: 通知管理列表按类型、接收人、时间筛选。
    - expect: 删除后不再出现在管理列表。

#### 11.5. 角色权限页面批量选择与保存

**File:** `e2e/admin-users-notifications.spec.js`

**Steps:**
  1. 管理员访问 /permissions，选择 researcher 或 viewer，使用全选、清空、仅读权限按钮并保存。
    - expect: 权限树勾选状态正确变化。
    - expect: 保存后重新选择角色仍保留配置。
    - expect: 相关用户重新登录后权限生效。

### 12. 错误处理、网络异常与安全回归

**Seed:** `e2e/seed.spec.ts`

#### 12.1. API 401 自动回登录页

**File:** `e2e/error-security.spec.js`

**Steps:**
  1. 登录后清空 token 或 mock 任一业务 API 返回 401，再访问受保护页面。
    - expect: 用户被重定向到 /login。
    - expect: 本地用户状态清理。
    - expect: 不会显示半登录状态。

#### 12.2. API 403 权限错误有可理解反馈

**File:** `e2e/error-security.spec.js`

**Steps:**
  1. 以无权限用户调用受限页面或通过 route mock 返回 403。
    - expect: 页面跳转 /dashboard 或显示权限不足提示。
    - expect: 受限按钮不应可见。
    - expect: 不泄露受限数据。

#### 12.3. 列表页 API 500 和网络断开处理

**File:** `e2e/error-security.spec.js`

**Steps:**
  1. 对 /api/datasets、/api/tasks、/api/models 等列表请求 mock 500 或离线网络，再加载页面。
    - expect: 页面显示错误提示或空状态。
    - expect: loading 能结束。
    - expect: 恢复网络后点击查询/刷新可重新加载。

#### 12.4. 表单重复提交防护

**File:** `e2e/error-security.spec.js`

**Steps:**
  1. 在上传、创建任务、发起评估、发送通知等表单中快速双击提交按钮。
    - expect: 提交期间按钮 loading 或禁用。
    - expect: 后端仅创建一条记录。
    - expect: 重复请求不会导致 UI 状态错乱。

#### 12.5. 输入内容转义与 XSS 回归

**File:** `e2e/error-security.spec.js`

**Steps:**
  1. 在数据集名称、基础模型名称、任务名称、通知标题、备注等文本字段输入包含 <script>、HTML 标签和特殊字符的值并保存后查看列表/详情。
    - expect: 页面按文本展示或安全转义。
    - expect: 没有 alert、DOM 注入或控制台安全错误。
    - expect: 搜索和删除仍能正常处理特殊字符。

#### 12.6. 响应式布局基础可用性

**File:** `e2e/error-security.spec.js`

**Steps:**
  1. 在桌面、平板、移动宽度下分别访问登录页、主布局、任务创建弹窗、模型详情、对比评估工作台。
    - expect: 主要文本不重叠。
    - expect: 表格、弹窗、抽屉可滚动和操作。
    - expect: 关键按钮不被遮挡。

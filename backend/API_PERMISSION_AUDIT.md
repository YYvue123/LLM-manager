# API 权限审计报告

## 一、已正确配置的接口 ✅

| 模块 | 接口 | 权限 | 说明 |
|------|------|------|------|
| auth | POST /login, /register | 无 | 公开接口，正确 |
| dashboard | GET /stats, /task-trend, /gpu-usage | dashboard:view | ✅ |
| datasets | GET / | dataset:list | ✅ |
| datasets | GET /{id}, /{id}/preview, /{id}/download | dataset:view | ✅ |
| datasets | POST /upload | dataset:create | ✅ |
| datasets | POST /batch-delete, DELETE /{id} | dataset:delete | ✅ |
| tasks | GET / | task:list | ✅ |
| tasks | GET /{id} | task:view | ✅ |
| tasks | POST /, POST /{id}/retry | task:create | ✅ |
| tasks | POST /{id}/stop | task:stop | ✅ |
| tasks | DELETE /{id} | task:delete | ✅ |
| base_models | GET /, /options, /{id} | base_model:list, view | ✅ |
| base_models | POST /, PUT /{id}, DELETE /{id} | base_model:create, edit, delete | ✅ |
| models | GET /, /options, /{id} | model:list, view | ✅ |
| models | GET /{id}/files | model:view | ✅ |
| models | GET /{id}/download | model:download | ✅ |
| models | POST /{id}/chat | model:inference | ✅ |
| models | POST /{id}/deploy, /{id}/undeploy | model:deploy, undeploy | ✅ |
| models | DELETE /{id} | model:delete | ✅ |
| users | GET / | get_current_user + 内部检查 user:list | ✅ |
| users | GET /me | get_current_user | ✅（仅本人） |
| users | GET /{id} | get_current_user + 内部检查（本人或 user:list） | ✅ |
| users | PUT /{id} | get_current_user + 内部检查 user:edit | ✅ |
| users | POST /, DELETE /{id} | require_admin | ✅ |
| notifications | GET /mine, /mine/unread-count, POST /mine/* | notification:view_mine | ✅ |
| notifications | GET /, POST /, DELETE /{id} | notification:list, create, delete | ✅ |
| roles | GET /, /permissions, /{id}, PUT /{id} | role:list, view, edit | ✅ |
| system_monitor | GET /stats | system_monitor:view | ✅ |

---

## 二、需修复的接口 ⚠️

### 1. tasks：training-params-spec、estimate

| 接口 | 当前 | 问题 | 建议 |
|------|------|------|------|
| GET /tasks/training-params-spec | get_current_user | 任意登录用户可获取训练参数规格 | 改为 require_permission("task:create") |
| GET /tasks/estimate | get_current_user | 任意登录用户可调用预估接口 | 改为 require_permission("task:create") |

**说明**：这两个接口仅用于创建任务表单，仅需创建任务的用户才应访问。无 task:create 的用户通过直接调用 API 可获取参数定义和预估结果，与权限模型不一致。

### 2. users：/options（已修复）

| 接口 | 原状 | 修复后 |
|------|------|--------|
| GET /users/options | get_current_user，任意登录用户可获取全部用户 | get_current_user + 权限判断：有 user:list 返回全部，否则仅返回当前用户 |

**说明**：既避免无权限用户获取全部用户列表，又保证研究员等可筛选「创建人=本人」。

---

## 三、已实施的修复 ✅

1. **tasks.py**：`get_training_params_spec`、`estimate_training` 已改为 `require_permission("task:create")`
2. **users.py**：`list_user_options` 已改为：有 `user:list` 返回全部用户，否则仅返回当前用户

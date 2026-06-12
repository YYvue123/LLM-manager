# Project Instructions

## Permission Workflow

When adding a page, button, or API that needs permission control, complete the related permission updates in the same change.

1. Frontend buttons/pages
   - For buttons, add `v-if="userStore.hasPermission('resource:action')"` or `v-permission="'resource:action'"`.
   - For routes, declare the permission code in `meta.permission`.

```vue
<!-- Button -->
<el-button v-if="userStore.hasPermission('model:inference')" @click="...">推理测试</el-button>

<!-- Wrap a whole block, such as a dropdown menu, with v-if -->
<el-dropdown v-if="userStore.hasPermission('model:download')">
  <el-button>下载</el-button>
</el-dropdown>
```

2. Backend APIs
   - Use `require_permission("resource:action")` on the matching route.

```python
@router.post("/{id}/chat")
async def chat(..., current: User = Depends(require_permission("model:inference"))):
```

3. `backend/app/permissions.json`
   - Add the new permission to the `permissions` array.

```json
{"resource":"model","action":"inference","name":"推理测试"}
```

4. `backend/app/services/permission_loader.py`
   - If the action is not already in `ACTION_NAMES`, add it there.

```python
"inference": "推理测试",
"download": "下载",
```

5. `backend/app/services/rbac.py`
   - Add the new permission to roles such as `RESEARCHER_PERMISSIONS` and `VIEWER_PERMISSIONS` according to business needs.

6. Run permission collection.

```bash
cd frontend && npm run collect-permissions
```

Permission code format:
- Use `resource:action`, such as `model:inference` or `dataset:download`.
- Keep `resource` aligned with existing modules: `dataset`, `task`, `model`, `base_model`, `prompt_template`, `capability`, `scenario`, `compute_node`, `user`, `role`, `notification`, `system_monitor`.

---
description: 用 Playwright healer 代理运行并修复失败的测试
---

使用 `@playwright-test-healer` 子代理运行 `frontend/e2e/` 下的所有测试，并逐个修复失败用例。

- 修复选择器漂移、断言与时序问题，优先采用健壮、可维护的写法
- 确实无法修复且确信用例本身正确时，标记为 `test.fixme()` 并加注释说明
- 修复前确保前后端服务已启动

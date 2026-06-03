# plan-auth-session.spec.js 测试报告

## 基本信息

| 项目 | 值 |
| --- | --- |
| 测试计划来源 | `frontend/specs/full-e2e-test-plan.md` |
| 测试文件 | `frontend/e2e/plan-auth-session.spec.js` |
| 测试套件 | 认证、会话与全局导航 |
| 执行日期 | 2026-06-03 |
| 执行命令 | `npx.cmd playwright test e2e/plan-auth-session.spec.js --project=chromium` |
| 浏览器项目 | `chromium` |
| 前端地址 | `http://localhost:5173` |
| 执行结果 | 通过，`1 passed (8.9s)` |

## 覆盖测试点

| ID | 测试点 | 覆盖状态 | 结果 |
| --- | --- | --- | --- |
| 1.1 | 管理员登录成功并跳转仪表盘 | 已自动化通过 | 登录后进入 `/dashboard`，主布局、用户名和 localStorage token 均符合预期 |
| 1.2 | 错误凭据登录失败 | 已自动化通过 | 错误密码保持在 `/login`，登录框可见，主布局不可见 |
| 1.3 | 未登录访问受保护路由会带 redirect 返回登录页 | 已自动化通过 | 退出后访问 `/datasets`，跳转到 `/login?redirect=/datasets` |
| 1.4 | 未勾选记住我时使用 sessionStorage 会话 | 已自动化通过 | 取消“记住我”后登录，localStorage 不保存 `llm_token`，刷新当前页仍保持登录态 |
| 1.5 | 登录用户访问 `/login` 自动回到仪表盘并可退出 | 已自动化通过 | 登录态访问 `/login` 自动回 `/dashboard`，用户菜单退出后回 `/login` |
| 1.7 | 未知路由显示 404 并可返回首页 | 已自动化通过 | 访问 `/not-a-real-page` 显示不存在页面，点击返回首页后进入 `/dashboard` |

## 步骤结果

| 步骤 | 断言 | 结果 |
| --- | --- | --- |
| 输入 `admin / wrong-password` 登录 | URL 仍为 `/login`，`.login-box` 可见，`.main-layout` 不存在 | 通过 |
| 输入 `admin / admin123` 且默认记住我登录 | URL 为 `/dashboard`，主布局可见，用户名为 `admin`，localStorage 存在 `llm_token` | 通过 |
| 登录后访问 `/login` 并退出 | 访问 `/login` 自动回 `/dashboard`，退出后回 `/login` | 通过 |
| 取消“记住我”后登录 | localStorage 不保存 `llm_token`，刷新后仍保持登录态 | 通过 |
| 访问未知路由 | 显示 404/页面不存在信息，返回首页按钮跳转 `/dashboard` | 通过 |
| 退出后访问 `/datasets` | URL 为 `/login?redirect=/datasets` | 通过 |

## 失败与风险

本文件本次执行无失败。

仍有一个细节风险：Playwright `storageState()` 不直接暴露 sessionStorage，因此 1.4 通过“localStorage 无 token + 刷新后仍保持登录态”间接验证 sessionStorage 行为，没有直接读取 sessionStorage 键值。

## 后续建议

后续若要进一步增强 1.4，可增加一个专用测试辅助函数读取 sessionStorage，或在应用内暴露测试环境专用诊断钩子。但当前断言已经能覆盖用户可感知行为。

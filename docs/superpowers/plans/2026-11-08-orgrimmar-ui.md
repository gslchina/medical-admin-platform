# 奥格瑞玛界面实施计划

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans. Steps use checkbox syntax for tracking.

**Goal:** 将用户选定的 B 样稿应用到可运行医务工作台。

**Architecture:** index.html 改为顶部导航及原生 details 管理员菜单；theme.css 在原样式后加载，覆盖全站材质、色彩和响应式布局；login.html 复用主题。server.py 仅增加本地样式静态路由，所有业务 API 保持不变。

**Tech Stack:** 原生 HTML/CSS/JavaScript、Python HTTP、Playwright。

**Spec:** docs/superpowers/specs/2026-11-08-orgrimmar-design.md

## Global Constraints

不改数据结构、统计口径、认证流程与密码；无新依赖、CDN、远程图片；不触碰正式数据及运行服务。

## Review Focus

- 移动导航后仍可访问全部六个主入口及管理员操作。
- 顶部菜单展开不得被内容遮挡；键盘与触屏能操作。
- 再长的表格只能内部滚动，不能撑破窄屏页面。
- 登录首次设置、失败提示、维护校验与保存预览均保持可读。
- 登录样式与主题能由现有静态路由和打包目录提供，未登录也能加载。

### Task 1: 导航、登录与全站主题

**Files:** medical_admin/static/index.html、login.html；新增 static/theme.css；medical_admin/server.py；tests/browser_workflow.py、test_http.py。

**Interfaces:** 保留 #nav、#asof、#today、#change-password、#logout、#shutdown 和原有所有对话框 id；新增 .app-header、.account-menu。/theme.css 为本地只读样式。

- [x] 先加桌面/窄屏主导航与管理员菜单操作测试，以及未登录静态样式访问测试，观察原页面失败。
- [x] 重排外壳，加入专用主题，统一列表、弹窗、表单及登录页；不改事件与业务模型。
- [x] 目标测试通过，检查所有已有浏览器流程。

### Task 2: 完整虚拟医院视觉验收与整合

**Files:** docs/奥格瑞玛界面验收-20261108.md、docs/screenshots；按截图发现修正 theme.css。

**Interfaces:** 复用 scripts.virtual_acceptance.seed 与 tests/browser_workflow.py 的隔离数据。

- [x] 1440/1366/390 三种宽度检查首页、人员、通讯录、科室人员/床位、编辑和登录；无 JS 错误或主页面横向溢出。
- [x] 跑全部后端、浏览器工作流、原有 smoke、语法与 diff 检查。
- [x] 独立只读审查本轮差异，修复重要问题后写验收记录。
- [x] 提交并快进本地主仓库，记录尚未推送和更新运行版的边界。

## 执行记录

2026-11-08：复用隔离工作区完成实现；60 项后端、30 项浏览器及原 smoke 通过。独立审阅未发现需要修复的问题，另查 11 种视口宽度。26 张完整虚拟医院截图已验收。冒烟路径同步为管理员菜单，其余业务断言保持。详见 docs/奥格瑞玛界面验收-20261108.md。

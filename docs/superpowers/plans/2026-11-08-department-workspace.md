# C 分栏布局与快速联系补齐

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans. Steps use checkbox syntax for tracking.

**Goal:** 按用户纠正，把 C 的科室目录/右侧工作区布局与 B 的铁木赤铜视觉结合，并补齐样稿中的快速联系。

**Architecture:** app.js 内独立 departmentWorkspace 闭包负责首页分栏，直接使用现有查看日期投影和科室/通讯录 helper。首页内嵌区使用独立状态和 DOM id，与详情弹窗互不覆盖。保留所有原有业务入口与保存流程，不修改数据库。

**Tech Stack:** 原生 JavaScript/CSS、Python HTTP、Playwright。

**Spec:** 用户选择 C 布局，并指出 B 源码缺少样稿中的快速联系。本计划补充此前 docs/superpowers/specs/2026-11-08-orgrimmar-design.md：保留 B 视觉，首页采用 C 分栏，不再沿用旧首页概况表作为主体。

## Global Constraints

科室、人员、床位、轮转统计及登录密码不变；不建立第二套通讯录或新的常用联系人数据库。正式 8765、旧演示 8877 不重启、不改资料；先验证源码与独立虚拟预览。

## Review Focus

- 选择科室、切日期后，数字/人员/床号/电话均来自同一份 state。
- 首页工作区与弹窗分区状态、id 和返回互不干扰。
- 公用电话默认只列启用项；搜索可查启用的人员电话、用途、分组，停用/离职项不误入快速联系。
- 改号码后当前查询刷新，历史日期仍保留旧号码，不复制或写死示例号码。
- 无启用科室、无匹配科室、无电话、历史早于建档时有正常空状态；窄屏科室选择和联系人可达。

### Task 1: 真实数据分栏与联系入口

**Files:** static/app.js、index.html、login.html、style.css、server.py；移除已合并的 theme.css；tests/browser_workflow.py、browser_smoke.py、test_http.py。

**Interfaces:** departmentWorkspace.render() 替代旧 renderDashboard 主体；#department-directory 左侧目录，#workspace-department 独立科室内容，#quick-contact-list 展示真实通讯录；保留 .stat、#global-search、#global-results 等原有查询入口。组件定义在 app.js 业务初始化之前，继续使用原静态资源入口。

- [x] 先加分栏切科室、快速联系修改/历史、床位日期投影、空状态及窄屏浏览器测试，观察旧页面失败。
- [x] 实现目录、内嵌人员/床位/联系/历史入口以及独立状态；快速联系默认显示公用电话，搜索覆盖启用通讯录与在职人员。
- [x] 目标测试通过，完整虚拟医院核对样稿关键模块均出现。

### Task 2: 回归、审阅与源码整合

**Files:** docs/C布局与快速联系验收-20261108.md、使用说明及截图。

- [x] 全部后端/浏览器/smoke、语法和 diff 检查；桌面和窄屏截图覆盖目录、各分区和快速联系。
- [x] 新上下文只读审阅本次差异，修复重要问题。
- [x] 更新使用说明，提交并快进本地 main；提供独立虚拟预览，不更新正式服务或应用包。

## 执行调整

只读检查确认旧正式进程仍从源码目录读取静态文件，但不识别新增 theme.css 路径（公开资源返回404）。为保持旧进程可加载，首页组件改为 app.js 内独立闭包，主题合并到 style.css；页面仅引用现有资源路径，无须重启正式服务。新后端保留 theme.css 到 style.css 的兼容别名。该调整不涉及资料或密码。

## 完成记录

60 项后端、35 项浏览器与原 smoke 均通过；18 张分栏/快速联系截图及登录样式已检查。独立审阅未发现可确认缺陷，并复核了资源整合。验收详见 docs/C布局与快速联系验收-20261108.md。

# 医务工作台界面与日常维护优化 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** 在已确认页面结构上提升可读性、可访问性和手动维护效率，并验证规模与回归。

**Architecture:** 继续使用原生 HTML/CSS/JS、Python HTTP 服务及现有日期投影。样式逐块收敛到语义变量；不改变数据库。隔离工作区完成后将验证过的改动同步回源码工作区。

**Tech Stack:** Python 3.12、SQLite、原生 JS/CSS、Playwright/Chrome。

**Spec:** docs/新Skill项目评估与优化规划-20261108.md

## Global Constraints
- 六个导航、B铁木赤铜风格、首页分工、科室目录和床位统计口径保持。
- 数据和密码不改；本轮不推送、不更换正式安装包；未实测平台明确列出。
- 用户已批准按规划执行；本计划是细化记录，不再重复要求批准。

## Review Focus
- 键盘操作后重新渲染的排序按钮仍可继续使用。
- 旧日期查看时普通维护默认今天，确认区区分查看日与生效日。
- 科室跨病区调整后可返回同一科室，不落回首个科室。
- 窄屏和200%缩放不能靠隐藏功能或缩为10px容纳布局。
- 大量记录过滤后导出和批量选中仍保持原有范围。

### Task 1: 可访问名称与操作状态
**Files:** index.html、app.js、tests/browser_workflow.py。
**Interfaces:** 原有 dialog ID、排序 data-sort 保持；新增返回科室的闭包入口。
- [x] 加真实浏览器用例：命名链接/弹窗、当前导航、键盘排序后焦点；先运行确认失败。
- [x] 关联标题、增加跳到正文入口、标记 aria-current/aria-sort、保留排序焦点。
- [x] 运行针对性浏览器测试。

### Task 2: 阅读与窄屏布局
**Files:** style.css、docs/界面设计约定.md。
**Interfaces:** 现有 class 与资源路径保持，不新增CSS入口。
- [x] 建立深浅表面、文字、字号、间距变量，应用于实际控件及核心信息区。
- [x] 增大功能文字、合理触控区域，压缩窄屏维护页牌匾，继续保留图标文字导航。
- [x] 在1440/1366/390和200%缩放检查截图及实际颜色，修复溢出。

### Task 3: 手动维护与返回路径
**Files:** app.js、tests/browser_workflow.py。
**Interfaces:** departmentWorkspace.openDepartment(id)，bedContext.returnDepartment。
- [x] 新增真实场景用例：维护页转到导入导出；从非首科室调床并返回；历史维护确认显示两个日期。先失败后实现。
- [x] 将科室/人员维护顶部导入移入既有导入导出入口；保留当前范围导出和新增。
- [x] 统一提示、确认区日期和保存中反馈；床位调整保留科室来路。
- [x] 回归针对性用例。

### Task 4: 规模、回归与交付
**Files:** scripts/benchmark_workspace.py、docs/Skill优化验收-20261108.md。
- [x] 临时库生成1000人员/3000床号及历史，测状态投影、渲染与搜索；记录瓶颈后再决定性能实现。
- [x] 后端全套、浏览器全套、smoke、JS语法、diff检查。
- [x] 运行一次机械检测器，人工核对误报；独立整批只读审阅。
- [x] 同步验证过的源码，生成前后截图和验收报告，明确安装包/Windows/手机实机边界。

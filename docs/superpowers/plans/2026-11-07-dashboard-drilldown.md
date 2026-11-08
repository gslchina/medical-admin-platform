# 首页统计与科室工作区实施计划

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans. Steps use checkbox syntax for tracking.

**Goal:** 首页数字可核对到相同范围的名单或汇总，科室人员、床位和电话可直接切换。

**Architecture:** 复用现有 state 投影、表格及详情返回栈。我的实现选择是将科室详情扩为宽版工作区并提供分区按钮，保留原列表筛选与返回行为；不新增独立业务模块。汇总入口使用可刷新的 hash 路由，不改数据库与统计定义。

**Tech Stack:** 原生 JavaScript/CSS、Python/SQLite、Playwright unittest。

**Spec:** docs/superpowers/specs/2026-11-07-workspace-workflow-design.md；本轮只落实用户接受的界面评估中前两项。

## Global Constraints

- 不改变人员、病区、床位与脱岗统计口径，不新增依赖，不触碰正式数据库及密码。
- 使用独立虚拟数据；本轮只更新源码，不推送、不重启运行服务、不打包。
- 科室管理保留综合查看入口，科室与人员维护仍在数据管理。

## Review Focus

- 首页名单的状态过滤必须与数字一致，并可切回全部记录。
- 轮转按人去重，未开始、已结束、取消阶段及非在职人员不进入当前名单。
- 数量台账与床号明细数量不同，汇总保留统计依据及缺口，不混加。
- 历史日期变化、页面刷新和详情返回后，内容仍来自当前日期投影。
- 科室切换分区、进入关联档案返回、异步历史响应不能覆盖较新的交互。

### Task 1: 首页统计钻取

**Files:** medical_admin/static/app.js；medical_admin/server.py、excel.py；tests/browser_workflow.py、test_http.py。

**Interfaces:** #data/people/active、#departments/active 默认对应状态筛选；#beds/summary 展示 state.bed_summary；#rotations/current 复用 people 表格，限制为 status=在职 且 rotation_label=轮转，每人一行。导出复用当前 visibleRows。

- [x] 增加四类点击、当前轮转导出与历史日期的失败浏览器测试。
- [x] 执行测试确认缺失行为，再实现路由、汇总页与当前轮转名单；提供查看全部入口。
- [x] 执行目标测试，核对相同日期的名单与统计值。

### Task 2: 科室宽版工作区

**Files:** medical_admin/static/app.js、style.css；tests/browser_workflow.py。

**Interfaces:** departmentTab=people|beds|contacts|archive；selectDepartmentTab(tab) 只切换可见分区。detailContext/restoreDetailContext 保存并恢复 tab、scope、展开及滚动位置；科室详情采用最大 1180px 宽度，其他对象保持现有宽度。

- [x] 增加宽度、分区可达性、返回后保留分区及历史刷新的失败测试。
- [x] 将人员、床位、联系方式、资料历史分区；分区按钮固定在详情标题区，复用原组件与保存流程。
- [x] 更新已有测试中依赖长页面的操作路径，保留原业务断言。
- [x] 执行全部后端、浏览器回归和 smoke；用完整虚拟医院检查桌面及窄屏截图。
- [x] 新上下文审阅并处理重要问题；记录验收结果后提交源码并快进本地主仓库。

## 执行记录（2026-11-08）

- 用户确认继续原计划，沿用既有隔离工作区，完成两项界面优先项。
- 独立审查指出空名单导出全量、轮转导出缺少当前科室；已先复现、修复并复核。导出改为 kind=rotating 专用报表，ids 保留空范围语义。
- 59 项后端、29 项浏览器工作流及原有 smoke 通过；完整虚拟医院核对与 12 张分区截图完成。详见 docs/界面优化验收-20261108.md。
- 后续密度、操作区、导入入口及长表格优化不在本次完成范围。

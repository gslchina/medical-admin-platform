# 医务工作台功能与工作流整理 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [x]`) syntax for tracking.

**Goal:** 在现有实现上理顺“查看情况、记录变动、追溯历史”，可靠回答科室人员、病区床号及全院联系方式三个高频问题。

**Architecture:** 保留现有六个导航入口、SQLite 全字段版本和 Store 保存校验。以日常手动维护为主，优先修正统计、编辑与日期保护，再整理科室详情、搜索与维护入口；导入主要用于首次建档，只做必要校验与去重。所有入口复用现有业务数据与 API，无需数据库迁移、前端框架或新增运行依赖。

**Tech Stack:** Python 3.12、SQLite、openpyxl 3.1.5、原生 JavaScript/HTML/CSS；unittest、既有 Playwright 浏览器验证。

**Spec:** [已确认的设计依据](../specs/2026-11-07-workspace-workflow-design.md)。六项任务已按计划执行；实际验证结果见 docs/工作流整理验收-20261107.md，最终独立审查单独记录。

## Global Constraints

- 正式科室档案管理临床、医技；正式人员档案管理医生、医技人员。
- 通讯录覆盖全院，职能、护理、行政、后勤等可以只建通讯录分组及联系人。
- 先维护科室再导入人员；未知科室阻止批量保存，不自动创建。
- 用户明确导入主要用于首次使用，后续基本手动维护；不要求反复整理 Excel，不扩展复杂导入功能。导出仍用于按需提供名单与汇总。
- 请假、进修、培训、外派是辅助记录，帮助解释人员情况，不增加首页重点区域。
- 核定床位与开放床位分开。病区采用数量台账或床位明细，两种依据不相加。
- 目前在岗＝当前科室人数－其中脱岗人数；不引入排班、考勤、患者入住或实时空床。
- 既有未来版本不被回溯修改自动重写；保留稳定 UUID、事务、revision 冲突校验、批次撤销和备份。
- 本次先验收源码，使用独立临时数据；不操作正式数据库、密码，不重启 8765/8877，不重新打包。
- 所有程序与文档修改进入隔离分支或 worktree；具体隔离方式在执行前按 using-git-worktrees 技能选择。

## Review Focus

- 从历史页面编辑今天的电话，以及编辑中更换日期，不得把旧科室和职称带回当前；Task 2 的真实浏览器测试覆盖。
- 日期切换请求乱序、保存前其他窗口有更新，不得采用过期基线或绕过 revision；Task 2 覆盖延迟响应和并发冲突。
- 部分床号尚未录入、多个病区混用统计依据，不得把已录床号当作全部开放床位；Task 3 覆盖分组与数量差额。
- 职能部门没有正式科室档案、关联人员有新号码或多种号码用途时，搜索与导出仍须正确且不重复；Task 4 覆盖。
- 已返回记录再导入旧 Excel，不得重新制造一条未返回的脱岗记录；Task 5 的必要导入回归覆盖。

## Files and Responsibilities

| 文件 | 责任与计划修改 |
| --- | --- |
| `medical_admin/db.py` | 修正当前轮转计数，新增科室派生的在岗人数和到期待处理人数；不改存储结构 |
| `medical_admin/excel.py` | 辅助记录导入去重及冲突；科室汇总输出与页面口径一致 |
| `medical_admin/static/app.js` | 编辑基线、差异确认、科室详情分层、名单筛选、按病区展示床号、统一搜索与维护跳转 |
| `medical_admin/static/style.css` | 复用现有色彩与组件，补充科室摘要、分组和差异展示，控制窄屏溢出 |
| `medical_admin/static/index.html` | 仅在现有编辑弹窗需要独立提示或差异容器时添加语义结构 |
| `tests/test_personnel_changes.py` | 导入、在岗及人员去向的回归用例 |
| `tests/test_workflows.py` | 轮转汇总与历史数据回归 |
| `tests/test_http.py` | 页面对应导出、日期与筛选结果的 HTTP 回归 |
| `tests/browser_workflow.py`（新增） | 独立临时服务及合成数据，按 unittest 用例验证交互与联动 |
| `tests/browser_smoke.py` | 编辑默认日期变化后，让首次建档测试明确指定基准日期；保留原测试覆盖 |
| `docs/使用说明.md`、`docs/接手指南.md` | 以最终实现更新入口、生效日期、纠错与统计口径 |
| `docs/工作流整理验收-20261107.md`（新增） | 记录实际执行命令、结果、源码提交与未验证范围 |

所有接口命名均为本计划的设计决策。未特别列出的 API 路径、存储字段和登录机制保持现有行为。先检查适用 AGENTS.md，再执行。

---

### Task 1: 统一日常维护后的科室统计

**Files:** Modify `medical_admin/excel.py` 的 `report()`，`medical_admin/db.py` 的 `Store.view()`；Test `tests/test_personnel_changes.py`、`tests/test_workflows.py`。

**Interfaces:**
- Consumes: `Store.view(at)` 及现有 `Store.apply()` 保存的手动变动。
- Produces: 科室派生字段 `on_duty_count: int`、`pending_rotation_count: int`；`rotation_count` 只计 `rotation_label == '轮转'`。

- [x] **Step 1: 在现有 unittest 类中加入数据回归。**

  `test_department_counts_separate_pending_rotation`：阶段内科室轮转为 1；结束后科室轮转为 0、待处理为 1、总人数仍为 1；全院轮转与各科轮转合计一致。

  `test_department_on_duty_counts_follow_dated_records`：总数 3，其中一人有两条重叠脱岗、一人只有不脱岗培训；断言总数 3、脱岗 1、在岗 2；返回当天在岗变为 3，早一天仍为 2。

- [x] **Step 2: 运行 `.venv/bin/python -m unittest discover -s tests -p 'test_personnel_changes.py' -v` 及 `-p 'test_workflows.py' -v`。** 新增计数用例应因当前行为失败；保留具体断言证据，不把环境错误当成复现。
- [x] **Step 3: 修改 `Store.view()`。** 派生统计从同一 `members` 人员集合计算，不写回版本；日常手动调科、轮转调整及返回后自动反映变化，不另维护汇总数字。
- [x] **Step 4: 修改 `report(view, kind)` 的科室汇总。** 人数列明确为“当前科室人数”，追加“其中脱岗”“目前在岗”“到期待处理”，职称结构继续对应全体当前人员；用表头定位断言导出值等于该日期 `Store.view()`，不依赖固定列号。
- [x] **Step 5: 重跑上述两个测试文件，确认全部通过后提交该任务。** 不调用正式数据库。

### Task 2: 修复已定科编辑，并使编辑基线与生效日期一致

**Files:** Modify `medical_admin/static/app.js` 的编辑、历史纠错、返回、定科和事件处理；必要时 Modify `static/index.html`、`static/style.css`；Create `tests/browser_workflow.py`，Modify `tests/browser_smoke.py`。

**Interfaces:**
- Consumes: `GET /api/state?date=...` 返回的日期、revision、实体及引用；现有 `POST /api/save` 的预检与保存接口。
- Produces: `async openEditor(k, id=null, preset={}, options={})`；`fieldInput(f, value, view=state)`、`editorFields(k, initial, view=state)` 使用编辑日期引用集，保持旧调用兼容。
- Produces: 独立 `editorContext` 保存 `{entity, id, effective, baseline, view, revision, correction, loadSequence}`；`async loadEditorBaseline(entity, id, effective)` 返回 `{view, row}`；`editorDiff(baseline, data, fields)` 返回 `{key, label, before, after}[]`，仅比较 schema 字段。

- [x] **Step 1: 建立浏览器测试夹具。** 使用 `TemporaryDirectory`、`Store` 和现有 `Server(('127.0.0.1', 0), store)` 分配空闲端口；只在临时目录设置测试密码和合成档案。Playwright 使用既有 `CHROMIUM_PATH` 可选配置，测试结束关闭浏览器、服务和连接。脚本使用标准 `unittest.main()`，不加入运行依赖。
- [x] **Step 2: 写以下真实页面回归并运行 `.venv/bin/python tests/browser_workflow.py WorkflowBrowser.test_settled_person_edit WorkflowBrowser.test_historical_edit_baseline -v`，确认现有实现失败。**

  `test_settled_person_edit`：合成人员早已定科，今天只改电话能够保存；完成日期不变、历史电话保留。重新更改完成日期而与生效日期不一致仍被拒绝。

  `test_historical_edit_baseline`：人员过去在甲科中级，今天已在乙科副高。从旧日期页面点普通编辑，断言生效日期默认今天、表单为乙科副高；只改电话保存，乙科副高不变。

- [x] **Step 3: 实现异步编辑加载。** 普通新建或编辑默认今天，明确传入的生效日期优先。现有记录从目标日期读取完整基线；找不到时不允许普通编辑隐式新建。引用选项从编辑快照读取，不替换主页面历史 `state`；异步调用方全部等待完成后再填定科、返回或纠错预设。只在完成日期本次发生变化时做定科日期一致性前端检查，与后端规则相同。
- [x] **Step 4: 实现日期变更、差异展示及保存。** 日期变化时暂停保存，询问保留或放弃已改字段；读取新基线后仅重放明确修改字段，展示前后差异。用请求序号忽略过期响应；日期加载失败时禁止保存错日期资料。基线 revision 对应本次读取，保存前预检并展示差异及生效日期，确认后携相同 revision 保存；遇并发冲突要求重新加载核对，不自动替换 revision 重试。
- [x] **Step 5: 明确历史版本纠错。** `options.correction` 携所选历史 payload 和来源日期；读取目标生效日基线后显示完整差异，目标记录不存在时明示此纠错将补入早期版本，须明确确认；普通编辑仍禁止隐式补建。保留 Store 事务和未来版本检查，并提示未来版本不会自动重写。
- [x] **Step 6: 补回归并运行 `.venv/bin/python tests/browser_workflow.py -v`。**

  `test_effective_date_change_keeps_only_intended_edits`：编辑电话后改日期并保留修改，科室与职称以新日期基线为准；选择放弃时恢复该日期原电话；加载失败不能提交。

  `test_editor_ignores_out_of_order_baselines`：拦截两个日期请求，后选日期先返回、前选日期后返回，最终表单与生效日期必须对应后选日期。

  `test_editor_concurrent_update_is_not_overwritten`：打开编辑后另一请求更新同一档案，再保存应报告冲突，后台新值不被覆盖。

  `test_explicit_history_correction_shows_full_diff`：点击明确纠错入口，确认前看见来源日期、目标日期、科室和职称等全部差异；取消不产生版本。

  `test_daily_manual_changes_keep_history`：通过页面手动新增人员、变更职称与职务、调科及修改号码；每次指定生效日期，保存后核对对应科室及通讯录，切回之前日期仍保留旧值，整个过程不使用导入。

- [x] **Step 7: 调整原 smoke 的新建助手显式填写测试基准日期。** 旧测试中预期历史生效的普通编辑也显式填写对应日期，不能为迁就测试恢复危险的默认值。运行 `node --check medical_admin/static/app.js`、既有 smoke 和新浏览器用例，通过后提交。

### Task 3: 将科室详情整理成先摘要、后明细的查询与维护入口

**Files:** Modify `medical_admin/static/app.js` 的 `detail()`、科室列表及相关事件，`static/style.css`；Test `tests/browser_workflow.py`。

**Interfaces:**
- Consumes: Task 1 的科室统计、现有 `state.bed_summary`、Task 2 的异步编辑接口。
- Produces: `departmentMembers(departmentId, scope='all', view=state)` 返回在职且当前计入该科的人员，scope 为 `all|on_duty|off_duty`；`gradeCounts(rows)` 返回正高、副高、中级、初级、未定级、待补充的计数对象。
- Produces: `departmentBedGroups(departmentId, view=state)` 返回按病区组织的 `{ward, count, detail, mode, beds}[]`；`beds` 只包含本病区和本科室床号。

- [x] **Step 1: 添加并运行 `WorkflowBrowser.test_department_members_and_grades`、`WorkflowBrowser.test_department_beds_grouped_and_incomplete`，确认目前缺少对应展示或筛选。** 前者断言人数 3、脱岗 1、在岗 2，点击各数字后名单与职称结构同步，空职称显示待补充；后者构造两病区、一处明细 2 床、一处数量 5 床但明细仅 2，断言总数为 7、床号分组正确、未补齐 3 张明确提示。
- [x] **Step 2: 重排科室详情。** 首屏先科室、主任、日期与联系方式，其次人员摘要和职称结构，再病区床位与电话；基本档案和历史默认折叠。人员详情内保留辅助记录，科室页仅显示简短标记和按需展开内容，撤下每个人旁边重复的大登记按钮，进入人员详情后维护。
- [x] **Step 3: 接通数字到明细。** 人员数字是有明确名称的按钮，选中范围同时控制名单和职称结构；空范围显示 0 和说明。床号按病区展示并可进入现有详情；显示位置、数量依据及补齐状态，差额为负时明确提示数量与明细需核对，不隐藏或伪造床号。
- [x] **Step 4: 接通就近维护。** 人员进入同一档案编辑，科室维护进入同一科室表单；科室床位“调整分配”定位现有床位列表并限定科室，数量病区定位对应数量台账。保留现有批量选择、目标科室、生效日期、预检查和保存前确认，不复制保存逻辑。
- [x] **Step 5: 补 `test_department_empty_history_and_bed_navigation`。** 无人员或床位时数字为 0；历史日期分组和名单对应当时情况；未录床号仍可找到数量台账；选择某病区床号调整后两科数字正确，调整前日期仍保持旧归属。运行这些浏览器用例及 Task 1 数据测试，通过后提交。

### Task 4: 统一查人、部门和公用电话的搜索，核对筛选导出

**Files:** Modify `medical_admin/static/app.js` 的 `resolvedContacts()`、`listRows()`、首页搜索和号码单元格；Test `tests/browser_workflow.py`、`tests/test_http.py`。只有 HTTP 测试实际发现导出不一致时修改 `medical_admin/server.py` 对应分支。

**Interfaces:**
- Consumes: 同一查看日期的 `state.data`；现有 `GET /api/export?entity=...&date=...&ids=...`。
- Produces: `resolvedContacts(view=state)` 返回现有通讯录投影，保留 `_person`、人员 UUID、分组、额外号码及停用状态；`contactSearchText(contact, view=state)` 返回含人名、工号、解析后的科室、分组、电话、短号、extra 和备注的规范化文本。
- Produces: `searchRecords(query, view=state)` 返回 `{entity, id, label, context, phone, short_phone, extra}[]`，person-backed 联系人统一定位人员详情，按目标 entity+id 去重。

- [x] **Step 1: 添加并运行 `test_search_functional_department_and_phone_purpose` 与 `test_search_linked_phone_uses_view_date`。** 没有正式科室档案的“医务科”分组、公用“总值班”及 extra 内“夜间”用途都能搜索，结果直接显示号码；同一关联人员不因自动投影重复出现，今天新号码、历史旧号码分别正确，工号前导零保留。
- [x] **Step 2: 让首页和通讯录查询共用联系人投影与搜索文本。** 人员、科室、床位仍可统一搜索；联系人结果显示名称、部门或分组、号码用途，不需要进入多层弹窗才能看到号码。详情及编辑继续回到唯一维护来源；无电话人员仍能按姓名或工号找到档案。
- [x] **Step 3: 添加 HTTP 测试 `test_filtered_contacts_export_uses_historical_projection`。** 临时服务创建关联人员、独立职能联系人、公用号码；以历史日期及指定 ids 导出，按表头断言只有匹配记录、电话为当时值，自动投影不会漏出或重复。若已有实现正确，保留其行为并记录通过，不为此重构服务器。
- [x] **Step 4: 浏览器补 `test_filtered_export_matches_visible_people_and_contacts`。** 选择日期、科室及职称后导出的人员 ID 集合等于可见列表；通讯录按职能分组及用途搜索后导出相同集合。下载表中日期与查看日期一致。
- [x] **Step 5: 运行新搜索浏览器用例及 `.venv/bin/python -m unittest discover -s tests -p 'test_http.py' -v`，通过后提交。**

### Task 5: 收尾首次建档导入的必要校验与去重

**Files:** Modify `medical_admin/excel.py` 的 `preview()`；Test `tests/test_personnel_changes.py`，沿用已有科室与人员模板和关联测试。

**Interfaces:**
- Consumes: `preview(store, entity, raw, at, sheet=None)`、`Store.normalize()` / `Store.apply()`。
- Produces: 预检继续返回 `{changes, items, errors, sheets}`，不新增保存协议、导入映射或冲突处理页面。

- [x] **Step 1: 加入四个必要回归。** `test_activity_reimport_is_unchanged`：保存后重导同文件，断言无错误、无 changes、行状态为无变化、实体仍为 1。`test_activity_import_duplicate_rows_and_conflicts`：文件内完全相同行只新增一次；同人同类型同开始日但非空资料不同则报错且预检不写库。`test_returned_activity_reimport_old_file_keeps_return`：返回日期为空的旧表不覆盖已经登记的返回，断言无错误、无 changes、返回不变；其他非空字段冲突则报错。`test_activity_import_keeps_distinct_overlapping_events`：不同类型或开始日的合法重叠仍允许导入。
- [x] **Step 2: 运行 `.venv/bin/python -m unittest discover -s tests -p 'test_personnel_changes.py' -v`，确认新增去重用例在现实现失败。**
- [x] **Step 3: 修改 `preview()`。** 辅助记录按人员、类型、开始日期查候选，沿用空白不覆盖规则后比较所有 schema 字段；唯一且完全相同则无变化，不同或多条候选则报冲突引导现有界面核对，不自动更新、合并或删除。跟踪文件内已预检候选以防相同行重复新增。保留整批事务及科室先建规则。
- [x] **Step 4: 重跑上述用例及已有首次人员导入、未知科室阻止保存、工号前导零、批量失败不写库测试，通过后提交。** 验证首次导入后可直接进入手动维护；后续再次使用导入仍须安全，不因低频而取消保护。

### Task 6: 以手动维护贯穿验收与最终文档

**Files:** Extend `tests/browser_workflow.py`；Modify `docs/使用说明.md`、`docs/接手指南.md`；Create `docs/工作流整理验收-20261107.md`。

**Interfaces:**
- Consumes: Task 1–5 的真实保存、查询、导出、历史及共享编辑能力。
- Produces: 可重跑的完整业务验收及注明源码版本、结果、未验证范围的报告；不产生新的业务接口。

- [x] **Step 1: 添加 `test_query_change_history_export_journey`。** 从搜索找到科室 → 核对人数职称床号 → 手动新增和变更人员、调人、调床、登记及确认返回、修改号码 → 核对双方科室及通讯录 → 查看变动前日期 → 下载并核对当时名单与分配。另用空白临时库验证一次首次模板导入、核对底账后直接手动维护；两类验收均不操作正式资料。
- [x] **Step 2: 运行一次完整验证。**

  `.venv/bin/python -m unittest discover -s tests -v`：全部通过，并记录实际数量。

  `node --check medical_admin/static/app.js`：退出码 0。

  `.venv/bin/python tests/browser_smoke.py` 及 `.venv/bin/python tests/browser_workflow.py -v`：全部通过、无页面 JavaScript 错误。已有浏览器环境不能运行时说明阻碍，不把源码检查等同于交互通过。

- [x] **Step 3: 检查新科室详情、编辑差异与搜索结果的 1366×768、1440×1050、390×844 截图。** 无页面水平溢出、按钮和日期可用、历史及不完整床号提示可读；窄屏自动化结果只声明该视口通过，不宣称实际手机预览兼容性已验证。
- [x] **Step 4: 更新说明与验收报告。** 分开介绍“首次建档”与“日常手动维护”，后者为主要操作说明；明确入口、在岗口径、数量未补齐、生效日期基线、历史纠错、导入冲突、未来版本及备份边界；区分已实现、已测试与未验证。不把旧 Mac 包、Windows 桌面或手机预览当作本次已更新验证。
- [x] **Step 5: 对照 Spec 做一次完整差异审查，检查只含计划范围及文档。** 执行 `git diff --check`；检查私有数据、auth.json、数据库与测试导出未加入版本库，通过后提交并报告提交号。保持现有运行服务与安装包不变，GitHub 同步及打包按用户后续安排。

## Plan Self-Review

- 设计第 1–3 节由 Global Constraints 与全部任务共同约束，范围未扩大到综合医务、任务或考勤系统。
- 人员、床位、日期规则分别落实 Task 1–3；全院通讯录与导出落实 Task 4；首次导入必要修复落实 Task 5；历史、数据保护与验证落实 Task 2/6。
- Review Focus 五项各有具名回归；截图及布局验证集中 Task 6，不为低风险样式另写实现镜像测试。
- 新字段只为 view 派生统计，新浏览器脚本只用于开发验收；无 schema、密码、打包或正式服务变更。
- 任务顺序为 1 → 2 → 3 → 4 → 5 → 6。优先完成日常手动维护与查询，再收尾低频导入保护。建议在同一会话由主执行者顺序完成，接口共享较多，避免同时修改 app.js。
- 已采集实现前失败与实现后通过的证据，实际测试结果及运行边界见验收报告。

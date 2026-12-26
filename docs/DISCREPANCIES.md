# Phase 0 差异登记

基准：MASTER_SPEC_v2 附录 A4.6；源码基线 457b298。只登记，不修复。下表逐行保留规范公式；行号相对基线。通过表示静态比较符合，动态证据见本次测试报告；不代表所有入口都同源。

| 编号 | 指标 | 规范 | 实现／判断 | 文件与行号 |
|---|---|---|---|---|
| A01 | 在职人员 | `\|P(D)\|`，包含返聘；不是 status 仅等于在职 | 一致：使用所述条件；数字与点击名单另列测试覆盖。 | medical_admin/db.py:328 |
| A02 | 退休返聘 | `count(P(D), status=退休返聘)`，是总数子集 | 一致：使用所述条件；数字与点击名单另列测试覆盖。 | medical_admin/db.py:328 |
| A03 | 医生／医技 | 分别按 category 过滤 P(D)；两者之和等于在职总数 | 一致：使用所述条件；数字与点击名单另列测试覆盖。 | medical_admin/db.py:328 |
| A04 | 人员构成占比 | 对应类别人数 ÷ `\|P(D)\|`，显示一位小数 | 一致：使用所述条件；数字与点击名单另列测试覆盖。 | medical_admin/static/app.js:164-165 |
| A05 | 人员安排当前状态 | 取消优先；已到实际返回日＝已返回；未到开始日＝待开始；D 大于预计结束日＝到期未确认；其余进行中 | 一致：使用所述条件；数字与点击名单另列测试覆盖。 | medical_admin/db.py:330-334 |
| A06 | 当前脱岗 O | P(D) 中存在至少一条“脱岗且当前状态为进行中／到期未确认”的安排 | 一致：使用所述条件；数字与点击名单另列测试覆盖。 | medical_admin/db.py:291-295,323 |
| A07 | 目前在岗 | `\|P(D)\| − \|O\|`；不减轮转人数 | 一致：使用所述条件；数字与点击名单另列测试覆盖。 | medical_admin/db.py:328; static/app.js:50 |
| A08 | 轮转总人数 | P(D) 中当前标签为“轮转”的人数 | 一致：使用所述条件；数字与点击名单另列测试覆盖。 | medical_admin/db.py:274-278,328 |
| A09 | 首页在岗卡辅助轮转 | 当前标签为轮转且不脱岗的人数；区别于轮转总人数 | 一致：使用所述条件；数字与点击名单另列测试覆盖。 | medical_admin/static/app.js:451-466 |
| A10 | 轮转／待安排派生 | 未定科生效前，存在有效阶段且 start≤D≤end 时覆盖当前科室并标轮转；未定科且无当前阶段时按既有计划标待安排／到期待处理；已正式定科则不再覆盖 | 一致：使用所述条件；数字与点击名单另列测试覆盖。 | medical_admin/db.py:270-286 |
| A11 | 启用科室 KPI | 启用、无 parent、属于业务科室（临床／医技且无职能祖先）的科室数；二级另计 | 一致：使用所述条件；数字与点击名单另列测试覆盖。 | medical_admin/db.py:328; schema.py:14-24 |
| A12 | 科室在职／在岗／脱岗 | 当前所在科室属于 S(d) 的 P(D)；在岗＝该集合人数－其中脱岗人数；一级与二级不能再次相加 | 一致：使用所述条件；数字与点击名单另列测试覆盖。 | medical_admin/db.py:307-322 |
| A13 | 科室进修 | 正式所属科室属于 S(d)、在职、存在当前有效脱岗进修的人数；保留与当前所在科室口径的区别 | 一致：使用所述条件；数字与点击名单另列测试覆盖。 | medical_admin/db.py:311-312 |
| A14 | 开放床位 B | 对每个病区，count_mode=数量台账取 allocations.count；否则数 beds 行；再求和。**仅统计状态为“启用”的病区（v2 决策 D1，覆盖 v1 原口径）**；现有 bed_summary 须据此调整并补测试 | 不一致 D1：bed_summary 未筛启用病区，污染总数、科室数和占比分母；清单虽与当前错误总数对齐，仍不符合 v2。 | medical_admin/db.py:335-346 |
| A15 | 核定床位 A | settings 单例的 approved_beds；独立于 B | 一致：使用所述条件；数字与点击名单另列测试覆盖。 | medical_admin/db.py:328 |
| A16 | 核定／开放差额 | 如展示，明确写 `B−A` 或 `A−B` 的标签；不是空床数 | 条件项：当前未见单独差额指标；不得解释为空床。以 A/B 独立值和测试侧公式保护，不伪造业务入口。 | medical_admin/static/app.js:826 |
| A17 | 科室床位与占比 | 归属 S(d) 的有效统计床位和 ÷ B；同一清单不同时列父级汇总和其子级重复求和 | 不一致 D1：bed_summary 未筛启用病区，污染总数、科室数和占比分母；清单虽与当前错误总数对齐，仍不符合 v2。 | medical_admin/db.py:317-318; static/app.js:169-183 |
| A18 | 首页床位全量清单 | 启用业务一级的聚合＋机动＋其他归属补齐＝B；零床科室可省略但不改变分母 | 不一致 D1：bed_summary 未筛启用病区，污染总数、科室数和占比分母；清单虽与当前错误总数对齐，仍不符合 v2。 | medical_admin/static/app.js:169-185 |
| A19 | 职称五格 | P(D) 按已登记正高／副高／中级／初级／未定级分组；空或不可识别值为待补充 | 正常归一化值一致；历史不可识别 grade 被 gradeCounts 漏计，G 可能被抬高，登记 D4。 | medical_admin/static/app.js:769,190-193 |
| A20 | 职称卡总数 G | `\|P(D)\|−待补充人数`；五格之和＝G，比例分母 G；“未定级”与“未填”不同 | 正常归一化值一致；历史不可识别 grade 被 gradeCounts 漏计，G 可能被抬高，登记 D4。 | medical_admin/static/app.js:190-193 |
| A21 | 预计返回 | O 中无到期未确认安排，取脱岗安排预计结束日最大值 E，满足 `D≤E≤D+30` 的人数 | 一致：使用所述条件；数字与点击名单另列测试覆盖。 | medical_admin/db.py:297-298,324-325 |
| A22 | 到期未确认返回 | O 中存在当前状态为到期未确认的脱岗安排，按人去重 | 一致：使用所述条件；数字与点击名单另列测试覆盖。 | medical_admin/db.py:326,328 |
| A23 | 轮转阶段将结束 | 有效阶段满足 `start≤D≤end≤D+30`，关联人员在职，按人去重；三个近期安排指标不可相加 | 一致：使用所述条件；数字与点击名单另列测试覆盖。 | medical_admin/static/app.js:192,238 |
| A24 | 待办督办 | 当前 office_items 中 kind=tasks 且 status≠已完成的条数 | 数值公式一致；四 KPI 为 section，无点击名单入口，登记 D3。 | medical_admin/static/office.js:32,39-40 |
| A25 | 进行中催收 | kind=collections 且 status≠已完成的批数；“进行中”是 KPI 标签，不仅等于进行中状态 | 数值公式一致；四 KPI 为 section，无点击名单入口，登记 D3。 | medical_admin/static/office.js:32,45-47 |
| A26 | 本周节点 | kind∈{tasks,collections,meetings}、未办结、date 在 T 所在周一至周日的条数 | 数值公式一致；四 KPI 为 section，无点击名单入口，登记 D3。 | medical_admin/static/office.js:27,31-32 |
| A27 | 本月已办结 | 六类办公项中 status=已完成且 completed_at 的本机年月等于 T 的年月；没有实际时间不计入 | 数值公式一致；四 KPI 为 section，无点击名单入口，登记 D3。 | medical_admin/static/office.js:32; office.py:137 |
| A28 | 督办逾期 | kind=tasks、未办结且 date<T；当天到期不逾期 | 一致：使用所述条件；数字与点击名单另列测试覆盖。 | medical_admin/static/office.js:39-40 |
| A29 | 催收逾期（v2 新增，决策 D2） | kind=collections、未办结且 date<T；当天不逾期。与督办逾期是不同对象，今日页“逾期事项”可分别显示并合计 | 部分实现／缺失 D2：未交胶囊 date<T 显示 late，但无独立催收逾期指标和点击名单。 | medical_admin/static/office.js:47 (partial only) |
| A30 | 专项应报 N | `\|unique(targets)\|`；现有约束 N≥1 | 一致：使用所述条件；数字与点击名单另列测试覆盖。 | medical_admin/office.py:53-63; static/office.js:47 |
| A31 | 专项已收 R | targets 中 received 有有效时间戳的 ID 数，不统计名单外残留键 | 归一化写入会剪除名单外键并校验时间；UI 直接 Object.keys(received).length，异常旧载荷未统一清洗，登记 D5。 | medical_admin/office.py:58-65; static/office.js:47 |
| A32 | 专项未交／进度 | `N−R`；`R/N×100%`；不与上传附件数等同 | 一致：使用所述条件；数字与点击名单另列测试覆盖。 | medical_admin/static/office.js:47 |
| A33 | 近期七天节点 | 同一未办结节点集合，`T≤date≤T+6`；选日期时改为 date=所选日 | 一致：使用所述条件；数字与点击名单另列测试覆盖。 | medical_admin/static/office.js:27,50-53 |
| A34 | 附件数／大小 | 按有效 file ID 计数／sum(size)；同名文件是不同版本，不去重为一个 | 一致：使用所述条件；数字与点击名单另列测试覆盖。 | medical_admin/attachments.py:14,22; static/office.js:83 |

## 已知差异条目

- **D1（已确认口径）**：仅启用病区计开放与科室床位。金样本 assert B=12、A科床位=6；现有读路径为19、13。样本为显式合成旧状态，因为写入校验会拒绝有分配的病区停用。涉及占比、首页全量清单均受影响。
- **D2（已确认新增）**：催收逾期独立指标与名单缺失；胶囊已有局部逾期外观，不能说完全没有日期判断。
- **D3（接口／交互缺口）**：四办公 KPI 无点击名单，数字和业务列表分别计算；待办清单能核对，但不能声称四个 KPI 都具备点击闭环。
- **D4（旧数据边界）**：static/app.js:769 只识别五档与空值，不可识别旧 grade 不落待补充；正常 schema 会拒绝此值，仍须用合成旧数据验证。
- **D5（旧数据边界）**：office.js:47 对 received 直接数键，不与 targets 取交集；正常 normalize 可保护，直接读取异常旧载荷可能违反 R 公式。

## 其他核验矩阵缺口

真实键鼠无操作锁定、统一抽屉、周期事项、批量催收等属于后续阶段，Phase 0 不实现。无接口的能力以明确契约差异记录，不用测试辅助 selector 冒充实现。

## 本次既有测试失败

本次后端99项、Node15项、smoke通过；浏览器123项有以下5个既有失败。不修复，不修改断言。

### B01

**Step 1.0 状态：已更新断言：卡头汇总深色；其他数字原色断言保留。** 原Phase0失败记录保留如下。

`browser_dashboard_headers.DashboardHeaders.test_responsive_header_geometry_and_synthetic_screenshots`

```text
Traceback (most recent call last):
  File "D:\create\medical-admin-platform\tests\browser_dashboard_headers.py", line 79, in test_responsive_header_geometry_and_synthetic_screenshots
    self.assertEqual(count.locator('strong').evaluate('(e)=>getComputedStyle(e).color'),'rgb(37, 99, 235)')
AssertionError: 'rgb(15, 23, 42)' != 'rgb(37, 99, 235)'
- rgb(15, 23, 42)
+ rgb(37, 99, 235)
```

### B02

**Step 1.0 状态：已更新断言：复用B01共享方法；browser_summary_cards.py未修改。** 原Phase0失败记录保留如下。

`browser_summary_cards.SummaryCards.test_five_width_screenshots_and_footer_alignment`

```text
Traceback (most recent call last):
  File "D:\create\medical-admin-platform\tests\browser_summary_cards.py", line 87, in test_five_width_screenshots_and_footer_alignment
    DashboardHeaders.test_responsive_header_geometry_and_synthetic_screenshots(self)
  File "D:\create\medical-admin-platform\tests\browser_dashboard_headers.py", line 79, in test_responsive_header_geometry_and_synthetic_screenshots
    self.assertEqual(count.locator('strong').evaluate('(e)=>getComputedStyle(e).color'),'rgb(37, 99, 235)')
AssertionError: 'rgb(15, 23, 42)' != 'rgb(37, 99, 235)'
- rgb(15, 23, 42)
+ rgb(37, 99, 235)
```

### B03

**Step 1.0 状态：未更新断言：40px放行条件不满足；保留原≤320px、等高及主图滚动断言。** 原Phase0失败记录保留如下。

`browser_workflow.WorkflowBrowser.test_cockpit_fixed_cards_with_25_departments_and_filter`

```text
Traceback (most recent call last):
  File "D:\create\medical-admin-platform\tests\browser_workflow.py", line 193, in test_cockpit_fixed_cards_with_25_departments_and_filter
    self.assertLessEqual(max(heights),320)
AssertionError: 493 not less than or equal to 320
```

### B04

**Step 1.0 状态：已更新断言：导航7项，增加DOM实测名称与严格顺序断言。** 原Phase0失败记录保留如下。

`browser_workflow.WorkflowBrowser.test_cockpit_visual_match_layout_and_navigation`

```text
Traceback (most recent call last):
  File "D:\create\medical-admin-platform\tests\browser_workflow.py", line 63, in test_cockpit_visual_match_layout_and_navigation
    expect(self.page.locator('#nav a')).to_have_count(6)
  File "D:\create\medical-admin-platform\.venv\Lib\site-packages\playwright\sync_api\_generated.py", line 15216, in to_have_count
    self._sync(
  File "D:\create\medical-admin-platform\.venv\Lib\site-packages\playwright\_impl\_sync_base.py", line 111, in _sync
    return task.result()
           ^^^^^^^^^^^^^
  File "D:\create\medical-admin-platform\.venv\Lib\site-packages\playwright\_impl\_assertions.py", line 465, in to_have_count
    await self._expect_impl(
  File "D:\create\medical-admin-platform\.venv\Lib\site-packages\playwright\_impl\_assertions.py", line 128, in _expect_impl
    _record_soft_or_raise(
  File "D:\create\medical-admin-platform\.venv\Lib\site-packages\playwright\_impl\_assertions.py", line 60, in _record_soft_or_raise
    raise error
AssertionError: Locator expected to have count '6'
Actual value: 7
Call log:
  - Expect "to_have_count" locator("#nav a") with timeout 5000ms
  - waiting for locator("#nav a")
    14 × locator resolved to 7 elements
       - unexpected value "7"
```

### B05

**Step 1.0 状态：已更新断言：循环内及重登录后导航均7项，并严格断言名称顺序；账户操作不改。** 原Phase0失败记录保留如下。

`browser_workflow.WorkflowBrowser.test_top_navigation_and_account_menu_work_on_desktop_and_mobile`

```text
Traceback (most recent call last):
  File "D:\create\medical-admin-platform\tests\browser_workflow.py", line 1108, in test_top_navigation_and_account_menu_work_on_desktop_and_mobile
    expect(self.page.locator('.app-header #nav a')).to_have_count(6)
  File "D:\create\medical-admin-platform\.venv\Lib\site-packages\playwright\sync_api\_generated.py", line 15216, in to_have_count
    self._sync(
  File "D:\create\medical-admin-platform\.venv\Lib\site-packages\playwright\_impl\_sync_base.py", line 111, in _sync
    return task.result()
           ^^^^^^^^^^^^^
  File "D:\create\medical-admin-platform\.venv\Lib\site-packages\playwright\_impl\_assertions.py", line 465, in to_have_count
    await self._expect_impl(
  File "D:\create\medical-admin-platform\.venv\Lib\site-packages\playwright\_impl\_assertions.py", line 128, in _expect_impl
    _record_soft_or_raise(
  File "D:\create\medical-admin-platform\.venv\Lib\site-packages\playwright\_impl\_assertions.py", line 60, in _record_soft_or_raise
    raise error
AssertionError: Locator expected to have count '6'
Actual value: 7
Call log:
  - Expect "to_have_count" locator(".app-header #nav a") with timeout 5000ms
  - waiting for locator(".app-header #nav a")
    14 × locator resolved to 7 elements
       - unexpected value "7"
```

## T4 新增核对

- **D6（下钻缺口）**：人员构成的医生／医技数无分类点击名单；科室进修界面入口**已关闭：不需要**（用户确认、决策 D6）。后端 study_count/study_person_ids 口径保留并以普通通过用例验证。人员构成医生／医技点击名单的预期失败保持不动。
- D1、D4、D5已用合成旧状态动态重现；所有 expectedFailure 的 docstring 明确引用登记编号，不宽泛跳过。
- A16 为“如展示”条件项：当前无单独差额或空床指标，测试核定值独立与不存在虚构空床字段，差额展示本身记不适用。
- 比率、G等派生展示按基础集合的名单核验；不假定每个百分比本身都可点击。缺失的分类与办公 KPI 入口独立登记。

## T5/T6 观察记录（不修复）

- **V01**：contacts-1024.png 中右侧操作列首屏部分被表格容器裁切；style.css:206使用表内横向滚动。全页无横向溢出不等于所有列首屏可见。保留截图供后续评审。
- **E01**：金样本浏览器快速导航／关闭时偶发合成服务 ConnectionAbortedError（WinError10053）；本次unittest没有因此失败，pageerror为空。保留诊断，不改server异常处理。
- 复核补齐独立空库前端比例、D1床位占比分母与清单总和，避免一个expectedFailure使后续断言永远不执行。截图pageErrors与缺工具blocked会使统一入口返回非零。

## DIFF-D7 — B03 首页底部三卡留白

活动已知差异：browser_workflow.WorkflowBrowser.test_cockpit_fixed_cards_with_25_departments_and_filter。保留原断言，Phase 2 解决。B01/B02/B04/B05 已按批准口径修正，移出活动集合。既有预期失败按完整测试 ID 登记，不放行未登记失败或意外通过。

## Phase 1C 第一批 · DIFF-D1 已关闭

按生效日筛出启用病区后，金样本开放床位从 19 张降至 12 张，A 科室（含子科）从 13 张降至 6 张，占比为 50.0%。核定床位仍为 10 张。首页清单与分配组、科室位置和 Excel 汇总使用同一统计范围。写侧模式切换仍核对原始分配，数量为零的台账引用仍阻止病区停用。上述五条 A14／A17／A18 用例转为普通通过，活动登记由 10 条减至 5 条。原失败见上文 A14、A17、A18。

## Phase 1C 第一批 · DIFF-D4 已关闭

首页与科室按五档精确值统计职称。空值和不可识别的旧值归入待补充，合法的未定级仍计入 G。合成旧记录的 G 从 7 降为 6，原 A19/A20 旧值用例作为普通用例通过，活动登记从 5 条减为 4 条。科室 Excel 使用相同分类，历史记录保留原始字符串。原失败见上文 A19、A20。

## Phase 1C 第三批 · 结案证据

2026-11-25 在临时合成库完成全量复验，退出 0，未登记失败、意外通过、缺失登记和应用 CSP 违规均为 0。活动差异仍为 DIFF-D2、DIFF-D3、DIFF-D5、DIFF-D6，共四项。首页压力用例的首次失败与本轮时序证据并列归档，根因仍未定位。[第三批验收结果](phase1/1C_BATCH3_RESULTS.md)

## 日常办公第二阶段 · DIFF-D3 与 DIFF-D5

2026-12-03 以临时合成库复核。DIFF-D3 的四张办公 KPI 卡按同次快照的事项 ID 打开对应名单。DIFF-D5 的收件进度只计应报名单中具有可解析时间的科室，合成旧载荷中名单外的收件键未计入。两例已成为普通回归断言，通过定向和全量浏览器核验。当前预期失败登记为 DIFF-D2 催收逾期独立指标和 DIFF-D6 职称分类点击名单。 [第二阶段验收记录](phase1/OFFICE_WORKFLOW_STAGE2.md)

## 科室管理 · 方案 A 的浏览布局例外

2026-12-08 用户选定方案 A 并确认实施首轮。科室管理沿用常驻科室目录和右栏详情，选科时原位更新，作为 Master Spec §3.3、§3.4、§5.4 和 Phase 4b 的浏览布局例外。身份信息、负责人、位置及统计范围放在详情首屏。人员、床位、联系方式先在本科室查看，维护跳到现有所属入口，返回恢复原查询位置。单科资料编辑沿用现有表单和生效日期校验。

新增科室、职能及停用科室的全量维护归口仍待确认。批量负责人核对仍按查看日期指定生效日，本轮在预览中明确显示实际写入的生效日期。

## 病区与床位 · Phase 4c 浏览布局例外

2026-12-08 用户确认此页采用页顶选楼幢、左侧病区列表和右侧常驻详情，作为 Master Spec §3.3、§3.4、§5.1 的浏览布局例外。病区概况、床位明细或数量台账、科室分配在同一页原位更新。完整台账、单条编辑、历史和批量维护复用现有入口。

页首单列全院核定床位。病区开放数、分配图和图例共用现有有效分配分组，按每个病区的统计依据计算。已登记床号单列，停用病区标明不计入统计。楼幢与全院核定的配置入口现位于数据管理，与 §2.2 R1 的归口差异留待单独确认。 [1440px 合成截图](phase4/ward-workspace-20261208/wards-1440.png) · [数量台账合成截图](phase4/ward-workspace-20261208/ward-quantity-1440.png)

2026-12-09 工作区只用于查看。页首是「工作区 | 维护」。工作区保留页顶选楼、左侧病区和右侧详情，不放新增、编辑、批量、导入和去维护的行内按钮。全院对照也在工作区里只读展示。楼幢、病区、床号、数量台账和核定的增删改留在维护分段，旧地址 `#beds/wards`、`#beds/beds`、`#beds/allocations`、`#beds/summary`、`#beds/config` 继续打开这些表。侧栏和裸 `#beds` 这一轮仍进入床位明细。`#data/buildings` 仍留在数据管理。

## 人员轮转 · 批量复制缺少保存前预览（第四批已处理）

2026-12-17 在临时合成库复核。[规范 §5.1](../MASTER_SPEC.md#51-台账型页面统一交互)要求批量操作先预览影响，再原子提交。现有[复制轮转计划](../medical_admin/static/app.js#L1406)选择目标人员和日期平移天数后，点击“复制并保存”直接提交，未逐人展示拟写入的科室、日期和备注。两名目标中一人有阶段冲突时整批未写入。去掉冲突人员后，来源人员的调期备注一并写入另一人，目标人员的总计划结束日保持原值。仅登记，未改实现。

2026-12-19 已按授权修正。复制只取有效阶段的科室和起止日期，个人备注及调期原因留在来源人。按人展示安排、空档、期限和冲突，生效日或选择改变后重新预览。提交沿用同一修订号，冲突整批回滚。见[人员管理回归](../tests/browser_personnel_workspace.py)。

## Excel 导入 · 确认内容与实际影响不一致（数据-01、通讯-02，第一批已处理）

2026-12-19 在临时合成库复核。[规范 §5.1](../MASTER_SPEC.md#51-台账型页面统一交互)和[§5.2](../MASTER_SPEC.md#52-生效日期交互)要求提交前预览影响。本次只登记差异，未改实现。

- [共用导入窗口](../medical_admin/static/app.js#L1392)的 9 类入口在预检后换成同名文件，旧确认仍可用。通讯录先预检甲、再预检乙，控制乙先返回，甲后返回时覆盖乙的结果。确认后临时库写入甲。单独换表、改日期或再次预检失败也未清除旧确认。
- [通讯录预检](../medical_admin/excel.py#L121)只改关联人员分机时，行内显示“无变化”，实际会写入人员档案。同一工号两行分机分别填 0072 和 0073，调换顺序会改变拟保存值，两次均未提示冲突。[空白值处理](../medical_admin/excel.py#L93)还会把纯空格当作清空原值，和[模板说明](../medical_admin/excel.py#L42)不一致。
- 版本冲突仍会拒绝保存。连续触发确认两次时实际只成功一次，但界面发出了两次请求。另模拟服务端已保存、回执不完整，页面提示先刷新核对，原确认仍可点击。

2026-12-19 第一批复验已覆盖旧预检失效、相同工号的冲突号码、同表及跨日期首次建档冲突。后续生效版本保留。见[导入预检](../tests/test_excel_import_preview.py)和[浏览器回归](../tests/browser_excel_import_preview.py)。

## 第二至四批 · 本地验收记录

2026-12-19 用户一并授权第二至四批。办公截止日改为选填，备忘转工作后才立项，多人或多科分工按同一事项 ID 统计。人员提醒从预计日期前 7 天开始，保留原有 30 天名单。当前规范见 [§4–5](../MASTER_SPEC.md)。附录 A4.6 保持原文。

- **导航过渡。** 已选方案 A。现阶段保留可用的七个入口与旧链接。人员管理整合档案、轮转与定科、安排、流向，侧栏同一入口保留“新员工轮转”文字。病区与床位仍排在人员管理前。人员与安排的旧资料入口打开同一人员管理界面。科室业务目录、全量维护的范围现已标明。旧数据管理页仍可访问科室和楼幢维护，尚未完成 §2.2 R1、R3 的最终归口。交换区按快照日导出，顶栏明示该日期。全库恢复与办公不显示查看日。暂不增加未实现的业务入口。
- **人员构成。** [现行界面约定](界面设计约定.md#L26)在宽卡片中把在岗条与插画放在圆环和分类卡下方。[旧测试](../tests/browser_workflow.py#L40)要求宽屏上插画位于分类卡右侧。沿用现行设计，保留原断言和失败结果。另验圆环、在职和在岗标识、单位、展开后各级条形图与刻度的位置。原 DIFF-D6 医生／医技点击名单、DIFF-D2 历史催收逾期保持原登记。
- **人员流向。** 院内跨科学习作为培训的接收科室登记，已定科人员的全日制跨科统计归属待定。按既有规则展示正式归属、当前科室、安排和在岗状态。支援批次仅依通知录入，间隔不推断为缺员。
- **历史记录与恢复。** 旧记录可能仍引用已经停用的病区。备份按生效日保留这种既有关系，拒绝找不到对象的引用。恢复、录入和迁移仍按原有规则检查停用关联。副本通过完整性检查并可下载，不能保证每种历史冲突都能直接写回。参见[历史关联回归](../tests/test_operation_safety.py)。
- **分期能力。** 第二批沿用同库附件和独立的完整 SQLite 副本。§6.1 的附件去重、外部目录和超过 3 天未成功提醒只评估可行性。第三批验收离线简报，§4.5 的可选模型接口单独验收。

## 退休、离职查档与第五批业务培训

2026-12-19，按[人员管理与业务培训](../MASTER_SPEC.md#L206)核对。以下结论来自隔离合成库。

- **查档范围。** 从“目前在岗”打开人员列表后，旧链接曾在状态筛选之外继续排除退休、离职和脱岗人员。已将入口范围改为可切换的筛选条件，空结果可保留工号并清除限制。状态生效日只取截至查看日的连续同状态版本，同一天以最后一次保存为准。首条记录已退休或离职时只说明首条档案日期。见[查档回归](../tests/browser_person_archive.py)。
- **旧链接加载。** 首轮全量检查中，人员旧链接用例在 1.5 秒内仍显示全院总览，诊断复跑通过。用户同意保留原判据排查。分别暂缓启动信息、首份快照和通讯录脚本均复现了同一现象。首轮未记录请求时序，具体慢项未知。已先按当前地址显示栏目和加载状态，资料到达后再开放操作。失败可原路重试。
- **培训归口。** 暂从人员管理进入，保留七个一级入口。任务、场次、核对与补考、汇总、培训附件按当前态独立保存，首次写入前备份，整库恢复兼容启用前的副本。旧办公事项原件只引用。按期间汇总不拆分跨界科室原数，待核场次不叠加。任务总结可保存，期间总结编辑后导出 Word 留存。见[统计与存储](../tests/test_training.py)、[整库恢复](../tests/test_training_http.py)和[页面回归](../tests/browser_training.py)。

## 第六批 · 会诊管理

2026-12-19 按[规范 §5.8](../MASTER_SPEC.md#58-会诊管理)实施，保留现行七个主入口。日常办公分区旁提供“医政管理 → 会诊管理”，可直接打开 `#consultations`。会诊与普通办公各自统计。待医政其他模块可用后再处理一级导航归口。该次沿用培训的同文件独立模块和共享抽屉，保留现有源码保护范围，未拆新脚本入口。

- 一场 MDT 讨论三例、外请两院，按一场、三例次统计。各院独立留存邀请及审批材料。月报按实际月份汇总，含外请分项与 MDT 可以重叠。参见[台账与恢复回归](../tests/test_consultations.py)。
- 首次留存采用用户确认的独立原档密码。原件内容与原名加密，台账字段、材料类别和操作时间仍属普通业务资料。调阅记录沿用单机账户，无法区分共用账号的实际操作人。备份校验密文和关联关系，解密及原文核验仍需对应密码。PDF 在本机按页预览，未放宽 CSP。参见[实际页面流程](../tests/browser_consultations.py)。
- 钉钉仅接收人工导出的原件。材料按经办人选择的类别核对，工作台不核实签章真伪，不代替审批或正式档案制度。

## A3 首页和导航第一批（2026-12-20）

用户明确批准按 A3 九入口实施，取代上文人员、培训、会诊的七入口过渡安排。当时范围见[九入口记录](phase4/a3-workbench/验收记录.md)，后续变更见[主规范第 2.1 节](../MASTER_SPEC.md#21-导航与页面职责a3十个入口)和 D4。本批保留原业务字段、数据口径、归档保护和主流程。第七批暂停。样稿里的试用指引、合成资料、虚构事项和跨模块模拟关联不写入正式程序。

- 实施前的入口将人员管理落到新员工轮转，培训随轮转选中，会诊随办公选中，数据管理默认显示科室维护。按九入口分别处理选中、旧地址、日期和返回。保持 `#beds` 明细和 `#beds/workspace` 只读工作区的区分。
- 原浏览器套件 280 项，1 项失败、2 项预期失败、1 项跳过。原[插画位置断言](../tests/browser_workflow.py#L40)要求插画在分类右侧；A3 沿用下方在岗条和等比插画。原[七入口数量和顺序](../tests/browser_workflow.py#L71)与新决定不兼容。保留原断言及运行结果，用普通测试验证本次决定。
- 原非浏览器套件 295 项，1 项跳过。B03 自检有 5 条失败记录（含子用例）。临时仓库没有继承本项目的 `core.autocrlf=true`。只向独立诊断进程传入同值后 B03 自检 7 项通过。未修改 Git 配置、测试基线、批准清单或运行器。

**本批实装与核验**　九个入口及旧链接已落地。见[四档对照](phase4/a3-workbench/四档对照.html)、[验收记录和逐项失败说明](phase4/a3-workbench/验收记录.md)及[核对数据](phase4/a3-workbench/核对数据.json)。

- 新增普通测试 17 项全通过。四档 84 次名单或床位汇总核对、44 次缩放与导航检查、20 次窄屏切换和 34 个新标签页直达链接核对通过。实装视觉已自行对照，尚待用户验收。
- 浏览器套件 297 项，通过 282，断言失败 9，超时 3，预期失败 2，跳过 1。与基线相比，原人员构成测试仍失败，另外 11 项未通过，涉及旧布局、七入口、文案、职称测试夹具、旧操作路径及复用旧导航断言的 CSP 巡检。另跑旧冒烟脚本停在楼宇入口。补充 CSP 巡检两轮合计 108 项通过，保留完整套件和独立脚本的失败结论。
- 非浏览器套件 295 项，默认环境的 5 条 B03 失败记录与改前一致。仅向测试进程传入仓库同值的换行配置后，294 项通过、1 项因平台跳过。保护检查通过。未修改原公式、受锁用例、批准清单或基线。

**旧验收复核（2026-12-20）**　原 12 项与新增 17 项同组复跑，原 9 项断言失败、3 项超时和独立冒烟中断均可复现。项目外候选走通了这些场景。隔离运行器验证 297 项，通过 294 项，保留 2 项预期失败和 1 项可选跳过。另用 13 个错误页面状态验证断言有效。原结果继续有效，候选未在项目中生效。见[项目外复核](phase4/a3-workbench/验收记录.md#项目外复核)。

## A3 后续与医政管理（2026-12-20）

按用户确认的整批安排推进。保留原有首败与预期差异，复验单独记录。A3 样稿中的会诊月报、培训补考和病区复核改为显式关联，禁止按标题猜测。保留所选查看日和今日办公两种时间语义。新版工作的所有验证使用临时合成库，安装包与正式资料分离。

按用户后续决定，医政管理新增医疗技术管理，与会诊管理并列，总计十个入口。DIFF-D6 医生、医技分别提供实名单，保留科室进修既有决定及跨科学习归属。DIFF-D2 历史专项在办公台账单列。批准的八文件和五文件差异分别在 `baa66af`、`8ebe6af` 生效。九入口提交隔离复验 297 项，294 通过、2 预期失败、1 跳过。十入口运行器首验发现公式测试最近一次历史提交引用错误，原五文件差异完整保留。

新断言首验发现分类名单中有两个同人详情入口，历史逾期筛选未覆盖右侧日历。收敛到一人一个详情入口，按专项名单同步筛选。名单、办理与布局相关浏览器 44 项通过，办公相关后端 98 项通过。十入口技术管理后端 65 项、导航与浏览器联测 29 项通过。首次合成数据和页面切换问题，以及 1024 宽度下选中项折行，均已保留首验并分别复验。上述为选跑，未替代整套或保护检查。

## 十入口整体验收补记（2026-12-20）

- 保留上文首败。批准的单处运行器差异已独立提交为 `c314ab9`。公式测试前序为 `767f495`，预期差异表前序为 `aa2a421`，未调整判据或改写批准记录。
- 人员构成环旧快照、客户端中断及旧库恢复问题分别按原用例修复。D2 历史催收专项和 D6 医生、医技名单在本轮正式套件中通过，跨科学习口径和附录 A 4.6 原公式保留。历史业务记录与运行器当前预期失败清单分别看待。
- 最终用构建版 Python 3.12.12 跑全量，后端 322 通过、1 个 Windows 专属用例跳过，浏览器 314 通过，Node 15 通过。首败、修复、单独复验和最终判定详见[整体验收](phase4/integrated/实施与验收.md)。
- 视觉对照是开发自查。样式工具仍报告 41 处既有页面色值，未新增，未修改基准。待核对 Windows 10、11 桌面运行，Mac 下载后的系统放行，以及用户对最终界面的确认。试用包未部署。

## Mac 试用验收补记（2026-12-20）

### 恢复暂存文件清理

按主规范第 6.1、7 节，启动清理应保留当前使用的数据库。在本机大小写不敏感的卷上，若库名符合 `restore-*.sqlite3` 且超过 60 秒，目录返回的名称与传入路径仅大小写不同，原来的路径比较可能把它选中。用临时合成文件拦截清理请求时，当前库与独立过期文件均被选中，首测退出码 1。默认库名不符合这个匹配条件。

清理时额外比对设备与文件编号。无法读取当前库身份时跳过本次清理，只记录不含路径的警告。原有目录范围、时间门槛、符号链接和备份目录保护保持不变。普通回归见[文件身份测试](../tests/test_restore_identity.py)。

### Mac 构建预检的临时目录

首轮全量在合成 Git 仓库的受保护变更正例上失败，诊断重跑仍失败。目录根为 `/var/…`，文件解析为 `/private/var/…`，原检查因路径边界不一致拒绝该正例。仅改用同一目录的实际路径，原组由 3 通过、1 失败变为 4 通过。构建预检现只为 macOS 测试子进程传入实际路径，保留原命令、受保护测试和判据。见[普通回归](../tests/test_macos_build_environment.py)及[单独运行全量验收](Mac运行与打包.md#单独运行全量验收)。

本机重新构建后，当前库的过期硬链接与新暂存文件均保留，独立过期文件被清理，重启可读原合成记录。最终全量 655 通过、0 失败、1 项 Windows 专属跳过。首次失败、包摘要和同机恢复边界见[Mac 复验](phase4/integrated/Mac复验.md)。本轮仅更新 Mac 试用包，前次 Windows 便携包未包含本次修复。

## 医疗技术管理的下次评价日期（2026-12-20）

在合成试用库中复现。跟踪评价已更新下次日期，分科台账和提醒使用更新值，项目详情仍把项目预定日期标成“下次评价日期”。跟踪评价未填日期时，详情也会重新显示旧值。

按主规范 §5.9 的手填周期和评价留痕要求，项目详情改用台账已有的下次评价日期。项目预定日期与之不同时另列。原登记、历次评价、提醒计算和存储格式均保留。首败和验证范围见[评价日期复验](phase4/integrated/评价日期复验.md)。

## VTE 专项及科室质控员（2026-12-24）

用户确认本批仅在原医务科工作台补 VTE 专项和医生兼任科室质控员。保留十一入口、原六表、抽查分派、逐份检查、审阅与整改流程，协作端账号和历史独立。VTE 沿用月度抽查，同一住院按实际经历的风险阶段分别核查，只算一份。中高危送检依院内指征，可选不适用且须说明原因。找不到实际风险等级时可选「风险未明确」，须说明原因，只查初始与动态两项评估并人工判定后送审。缺陷病历由检查人结合检查项和说明判定，医务科审阅，不自动判定，不影响归档评分。

原派发页从全体在职人员选人。用户要求医生可兼任科室质控员，派发默认仅列在任质控员，保留工号、原人员类别、主职务和已派记录，科主任不兼任。仅用合成资料验收，不接入新岗位页面，不动保护项。

## 医务科在主工作台办理病历质控（2026-12-24）

用户确认在医政管理之后、科室与资源之前单列「医疗质量与安全」，先开「病历质控」，全院总览可直达。原十个入口的相对顺序与日常办公保留。与旧十入口测试有预期冲突，保留原测试和保护记录，另用普通测试核对十一入口、分组及返回。

本批只办医务科业务。主站使用原登录、工号名册和受备份管理的主库。分派名单通过离线表交接，直抽逐份检查，回收后审阅，记录线下整改和复核。复用专项表、评分与导入导出，原独立试用端保留，两个库不自动同步。其余岗位页面与流转暂缓。

## 病历质控协作端与单机边界（2026-12-23）

原主规范 §1.2–1.3 限定单机离线、无临床端账号。本次用户要求第二阶段直接支持医务科、质控员、科室分工。按 §1.4 在同一源码项目中独立启动质控服务，只监听回环地址。原工作台的数据、账号、公式、入口和打包方式保持原样。多人流程和模拟网关经本机合成资料验证，院内其他终端尚未接入。

专项可同时检查运行与归档病历。专项未填阶段时预设归档，可整批调整或逐行指定。VTE 和临床路径以院内依据和人工核查记录试用，正式检查表待核。条款建议在本地运行。详见[试用说明](病历质控协作端.md)和[验收记录](phase8/质控验收/验收.md)。

## 底层维护与十一入口验收（2026-12-24）

主规范第 2 节及 D4 已确定十一入口。受保护的 [browser_workflow.py](../tests/browser_workflow.py#L19) 仍按十入口、三个分组核对，两个导航用例与复用它的整站安全巡检受阻。保留现有十一入口和旧测试原文。独立普通测试按已确认的十一入口和四个分组验收，质控测试不再向旧清单手工插入一项。锁定测试、审批记录与历史变更另议。

原全院总览为取得待办数发送质控 POST，导致登录来源测试额外观察到业务请求。汇总已改用经过登录校验的只读 GET，原 POST 仍兼容。退出程序原会略过部分未保存内容并声称已保存，现已统一检查。原备份提示漏列病历质控，现共用恢复模块名称。原业务字段、表结构、统计口径和锁定策略保持不变。详见[本轮核验](phase10/MAINTENANCE.md)。

## 运行病历常规检查（2026-12-24）

用户确认主工作台运行常规检查沿用江苏 2025 版完整 80 条，另查时限。原六项简表不能逐条核查，已派出的旧表和已保存结果仍须原样可用。新任务由服务端标记版本，80 条和时限结论同份送审，时限只记录核查结论与必要说明，不另定级、重复扣分或批量判合格。独立协作端、归档判级与专项口径保持原状。

## 视觉 V3 与主工作台的适用边界（2026-12-25）

用户确认[主规范 §3、D8](../MASTER_SPEC.md)的方向全推至十一入口。原三页样稿省略了部分筛选、字段与操作，验收以实际业务完整为准。人员常驻只读摘要可能压缩工号、所属、现所在和批量动作，质控若改成待办优先的整页队列会移动月度检查与全部待办入口。两项分别待决，本次保留人员原名单和质控月度检查、前五条及全部入口。科室与病区沿用已确认的原位浏览例外。

[总览导航](../tests/browser_workbench_navigation.py)、[首页读数](../tests/browser_dashboard_headers.py)和[工作流](../tests/browser_workflow.py)固定了侧栏、图表和指标带尺寸，部分读数、编辑值、外层底色、选科和边线也有精确断言。V3 雾蓝用于工作区，保留外层、导航、既定数值和底线。名单当前行、长表行线、输入轮廓各自使用专用变量。不得通过修改保护测试或附录公式处理视觉差异。

## 从提醒和待办连续办理（2026-12-26）

按[主规范 D9](../MASTER_SPEC.md)接续阶段 17 及 Q-V3。旧总览只能看名单，现由顶栏到期项进入原人员安排编辑器。旧质控在同一组明细中把首项从第一位移到第六位，见[跨月反例](phase23/合成复核与来源核对.md)。待办优先，月度管理独立切换，前五与全部统一顺序。人员只读摘要允许收起，窄屏和批选保留名单空间。以上均不改统计、数据库或授权口径。分项和组合结果见[阶段 24](phase24/实施与联合验收.md)。

## 预检定位和保存后的可读性（2026-12-26）

整批冲突只给出原因时，无法定位实际更新行。保留原写入条件，按可靠的对象与来源显示[冲突行或生效日期](phase25/导入定位复验.md)。整改重报时[只提示变化字段](phase25/回报变化复验.md)，仍由复核人决定。会诊空名单下的“查看全部”和质控佐证末字曾被浮动提示遮住。分别通过空名单留位、[回执随明细状态显示](phase25/回报提示遮挡复验.md)修正。复验见[阶段 25](phase25/研究应用与联合验收.md)。

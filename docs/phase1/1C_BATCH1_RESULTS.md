# Phase 1C 第一批 · 验证记录

**第一批结案。** 全量首次有 2 项未登记错误，均为公共 setUp 等待 #nav a 可见时 4000 ms 超时。基线 d51f709 同形复现，判定为既有间歇问题。唯一一次全量复跑通过。首次失败原样保留，根因未定位。详见[已知间歇风险](../RISKS_FLAKES.md)及文末的并列记录。

| 步骤 | 本地提交 | 实测结果 |
|---|---|---|
| A 源码门禁分段 | `4bc0b6c` | 提交前后各 15/15。原 Phase 2 自检 3 项、B03 自检 7 项、新自检 5 项。 |
| B 客户端断开 E01 | `9beb2f4` | 8 个合成传输用例通过。提交后连同 HTTP、恢复清理、Web 安全响应和浏览器回归共 48/48。 |
| C 停用病区 DIFF-D1 | `f1abed9` | 提交前后各跑 109 项（107 通过、2 项登记预期失败），另各跑 31 项后端回归，全部通过。109 项中含首页 63 项（61 通过、2 项预期失败）、B03 四档、标题、汇总、床位压力和通讯录回归。 |

D4 实现提交为 `3499b30a95e6b49ef9590da5594ee22cef4f7c37`。提交前去重运行 114 项，113 项通过、1 项登记预期失败（D6）。其中首页 63 项为 62 通过、1 项预期失败；其余覆盖两个字号夹具、标题、B03、床位压力、通讯录、分类契约及科室 Excel。定向回归预检为 UTC 05:50:31、本地 +08 为 13:50:31，两端日期均为 2026-11-19。[逐项回归日志](../../tools/.cache/phase0/1c-batch1/D4-before-commit.log)

A 的实际基点为 `a4682e577219b5193600f5563e71f2c6841bc774`，其祖先为 Phase 2 收尾 `d51f709`。原 11 项与新增 6 项的精确范围见[分段门禁实现](../../tools/run_phase0.py)。合成历史验证早期触及 db.py 后再撤回仍被拒绝，后段六个新路径获准，名单外源码、基点逆序或非祖先、后置冻结文件变动均被拒绝。原受锁自检仍直接验证历史越界样例。

B 的原始红灯中，响应头写失败共尝试 3 次，响应体写失败共尝试 4 次，截短的完整 JSON 曾得到 HTTP 200。修复后相应写入次数为 1、2；EOF 时保留原 revision，已提交后丢失响应则只保留一笔业务变更。流式恢复收尾及磁盘错误响应另有合成用例。首次基线驱动因在预检 Playwright 上下文内启动测试而报嵌套调用错误；关闭预检上下文后，原始 D1 五条与 D4 一条均以预期失败运行，活动登记共 10。E01 不参与差异计数。

### D1 摘除的登记

| 原用例 | 原断言转普通通过的结果 |
|---|---|
| `GoldenMedical.test_A14_D1_exclude_disabled_wards` | 开放床位 19 → 12，核定仍为 10 |
| `GoldenMedical.test_A17_D1_department_beds_exclude_disabled` | 含子科的 A 科室床位 13 → 6 |
| `GoldenBrowser.test_A17_D1_bed_share_denominator` | A 科室占比为 6/12＝50.0% |
| `GoldenBrowser.test_A18_D1_bed_full_list_and_denominator` | 首页床位卡头显示 12 张 |
| `GoldenBrowser.test_A18_D1_full_list_sum` | 独立清单求和为 12 |

五个原断言在工作区摘除装饰器前已按普通用例单独运行通过，并与三个新边界用例合计 8/8。登记与装饰器随 C 一起移除，活动登记 **10 → 5**。源记录仍见[差异盘点](../DISCREPANCIES.md)。分日期覆盖两种床位模式、科室位置、Excel 行及守恒、零数量停用校验和模式切换差额。[边界用例](../../tests/test_1c_bed_selectors.py)

### D1 像素与交互

固定查看日期为 2026-11-16。同一正常样本与两类单独注入的合成历史异常用于前后对照。表中为全页差异像素数。

| 合成数据与页面 | 1920 | 1440 | 1024 |
|---|---:|---:|---:|
| 正常 · 首页 | 0 | 0 | 0 |
| 正常 · 通讯录 | 0 | 0 | 0 |
| 仅旧职称异常 · 首页 | 0 | 0 | 0 |
| 仅停用挂床异常 · 首页 | 1322 | 1319 | 1322 |

床位异常图中，顶部开放床位、底部床位卡头及科室床位数和占比随分子分母修正。五档宽度逐项比对 730 个控件状态，其中 704 个可见启用控件中心命中；无横向溢出，前后几何一致。截图与原始 JSON 位于本机忽略目录。[改动前](../../tools/.cache/phase0/1c-batch1/before/) · [改动后](../../tools/.cache/phase0/1c-batch1/D1/) · [像素与差异边界](../../tools/.cache/phase0/1c-batch1/D1/pixels.json)

| 预检 | Python / Chromium | UTC | 本地 +08 |
|---|---|---|---|
| 截图前 | 两端均为 2026-11-19 | 01:57:40 | 09:57:40 |
| D1 改动后截图 | 两端均为 2026-11-19 | 02:00:35 | 10:00:35 |
| D1 提交前定向回归 | 两端均为 2026-11-19 | 05:15:45 | 13:15:45 |
| D1 提交后定向回归 | 两端均为 2026-11-19 | 05:22:41 | 13:22:41 |

### D4 首次失败与当时的停点（保留原始记录）

在 `f1abed9` 的临时应用源码副本及临时合成库上接入了首页职称的后端分组：`Store.view` 提供各档人数、人员 ID 与 G，首页读取该结果，原点击入口按 ID 取名单。此次只验证这条读取链路。真实工作区没有 D4 源码变更。Python 与 Chromium 日期均为 2026-11-19，UTC 为 05:29:07，本地 +08 为 13:29:07。

1. `GoldenBrowser.test_A19_A20_grades_count_denominator_and_click` 通过。五档比例与正高点击名单均符合原断言。
2. `GoldenBrowser.test_A19_A20_D4_unknown_legacy_grade_is_missing` 在验证进程内作为普通用例通过，G 为 6。磁盘上的装饰器及活动登记均保留。
3. 受锁的 `SummaryCards.test_large_grade_numbers_fit_compact_columns` 失败。它在浏览器内克隆人员、重设 ID 与 grade，共构造 99,999 名正高人员，再调用 render。后端合成库此时有一名副高人员，快照中正高为 0。首页读取该快照后，字号断言拿到 0。此用例在 D1 提交前和提交后均通过，失败发生在 D4 隔离验证。

```text
File "tests/browser_summary_cards.py", line 82, in test_large_grade_numbers_fit_compact_columns
    expect(first.locator('strong')).to_have_text('99999')
AssertionError: Locator expected to have text '99999'
Actual value: 0
Ran 3 tests in 18.308s
FAILED (failures=1)
```

[原测试](../../tests/browser_summary_cards.py) · [首败完整日志](../../tools/.cache/phase0/1c-batch1/D4-compatibility-first.log)。该测试的基线与当前 Git blob 同为 `0874f5b38480ec85d289e609caaaf9618e82da0c`。它属于 `baseline-before-overhaul` 的既有测试，受 B03 之后的历史冻结约束。`browser_output_security.py:132` 另有 1,234 人的同类内存样本；本轮首败后没有运行它的 D4 版本，其影响仅由源码核对得到。

**首次实验结束时的待决问题**：是否授权另拟两个字号夹具的适配与精确保护方案，使合成人员和后端职称分组对应，同时保留原字号、数字、溢出与安全断言？在当前授权下保留两份测试及门禁。Spec §6.4 要求医疗 KPI 与名单均来自后端，前端重新从人员记录推导职称人数会偏离该条款。

当时 D4 未提交，活动差异仍为 5。D4 像素对比、批末全量及正式文档提交均待处理。D1 首页与通讯录已经过五档验证。第二、三批尚未实施。

### 全量闸门

| 正式运行 | 未登记失败 | 登记差异 | 意外通过 | CSP 应用违规 | 退出码 |
|---|---:|---:|---:|---:|---:|
| 2.2 首次，导入预览竞态 | 1 | 11 | 0 | 0 | 1 |
| 2.2 完整复跑 | 0 | 11 | 0 | 0 | 0 |
| 2.2 小修后 | 0 | 11 | 0 | 0 | 0 |
| 2.3 内容定高 | 0 | 10 | 0 | 0 | 0 |
| 2.3 两行实验（存档） | 0 | 10 | 0 | 0 | 0 |
| 2.3 同排等高 | 0 | 10 | 0 | 0 | 0 |
| 2.3 CSS 清理 | 0 | 10 | 0 | 0 | 0 |
| 1C 第一批，首次全量（3499b30） | 2 | 4 | 0 | 0 | 1 |

Phase 2 巡检归并结果为应用 0、查看器内部 0、浏览器生成样式 3。历史运行原文及范围见 [Phase 2 收尾](../phase2/PHASE2_RESULTS.md)。第一批全量的两项未登记错误与受锁停点详见文末；运行器内置诊断结果单列。

## 受锁用例的浏览器端造数据清单

盘点基准为 D1 提交 `f1abed9`。按运行器 `tools/run_phase0.py:154–158,245–247` 的集合核对了基线下的 24 个测试文件及历史固定的四个新增文件。另外单查了 1,234 人回归。搜索范围为 `medical_admin/static/` 和 `tests/`，包括状态赋值、数组增改、Playwright 注入脚本和请求拦截；逐处区分浏览器内改数据、服务端临时造数和只控制请求时序。

| 文件与行号（D1 版本） | 数据的构造和消费 | 对下一批的影响 |
|---|---|---|
| `tests/browser_summary_cards.py:77–82`，受冻结保护 | 第 80 行以浏览器当前首条人员为模板，克隆 99,999 条，分别改 ID、工号和 grade（全部正高）。直接换掉全局 `state` 的人员数组和人数、医生数、医技数，然后调用 `departmentWorkspace.render()`。第 82 行要求首格显示 99999，后续断言检查字号和溢出。 | 若只读取服务端预先算好的职称计数，这组仅存在于页面内存的人不会被计入。 |
| `tests/browser_output_security.py:129–137`，随本批原样回归，未列入 B03 后置冻结集合 | 先在临时 Store 写一名正高，打开首页。第 132 行克隆这名人员 1,234 次，仅改 ID，沿用工号与 grade，直接替换 `state.data.people` 并重绘。第 136 行起检查四档宽度的 CSS 数字位数和溢出。 | 同样依赖页面当前人员数组。两个字号用例均未替换 HTTP 响应。 |

在上述冻结浏览器集合中，直接改写人员快照的命中只有 99,999 人这一处。病区、床位及数量台账均未发现同类改写。D1 版本 `medical_admin/static/app.js:420` 的正常路径从同日期的 `/api/state` 响应赋值并渲染。冻结的 `browser_workflow.py:1168,1194,1201,1535` 与 `browser_contacts_v2.py:148` 挂起请求或制造 HTTP 错误，未提供替换人员、病区或床位的响应；首页压力回归在服务端临时 Store 建样本。

冻结的 Node 搜索用例单列。它在 `tests/search.test.js:11,13` 构造人员、病区、床位视图；第 47 行替换为 55 名合成人员，第 51、114 行改电话或现科室，第 70、98、102 行追加人员，第 84 行改人员未定科及床位机动归属。这里调用纯搜索引擎，没有浏览器或服务端请求。

### D4 最小修复与逐值契约

此前“D4 首次失败与停点”记录的是仅从后端读取分组的隔离实验。用户随后批准保留页面快照的做法。浏览器按当前 `state.data.people` 分类，Python 按同一规则给 Excel 分组。首页卡头、百分比、职称点击名单、科室图和科室成员汇总均使用精确五档；文件导出的五档和待补充列对同一科室范围计数。业务日期、任职范围、API 回包、原始 grade、历史行及保存校验均沿用 D1。

D1 源码上，新增的异常用例以“期望 6 人，实际 7 人”失败。修复后先在测试进程内将原 D4 方法作为普通用例执行，原断言得到 6 人。它与新契约、名单、科室导出、空分母共 5/5 通过，才从磁盘摘除一个装饰器及一条活动登记。原测试代码和合成样本按 Git blob 校验只有装饰器一行差异。活动登记 **5 → 4**，余下 D2、D3、D5、D6 各一条；历史差异目录 `specDifferences` 保留原编号。

契约在真实 Chromium 与 Python 逐项核对五个合法档、空串、null、字面待补充、尾随 ASCII 空格、旧称主任医师、尾随全角空格、全角字母旧值，共 12 项。旧值进入待补充且原始文本仍可从历史读取。带未知值的全院样本五档为 1、1、2、1、1；待补充 3 人。五个按钮核对了每档精确人员 ID，含医生、医技、退休返聘。科室图及 Excel 的父科室五档合计 4 人、待补充 2 人；子科室五档合计 2 人、待补充 0 人。空库五档占比均为 0.0%。[契约测试](../../tests/browser_grade_contract.py) · [行为与导出测试](../../tests/test_1c_grade_selectors.py)

| D4 对 D1 的全页差异像素 | 1920 | 1440 | 1024 |
|---|---:|---:|---:|
| 正常首页 | 0 | 0 | 0 |
| 正常通讯录 | 0 | 0 | 0 |
| 仅停用挂床异常 · 首页 | 0 | 0 | 0 |
| 仅旧职称异常 · 首页 | 1015 | 1006 | 1007 |

旧职称样本只改变职称卡的 G、比例和缺失提示。三档差异外接框依次为 `[248,898,634,1144]`、`[167,898,451,1144]`、`[157,1042,964,1244]`。正常样本在 1920、1440、1280、1024、390 下共比对 730 个控件，存在、显隐、启用状态和几何均与 D1 一致，704 个可见启用项中心命中，页面无横向溢出。截图预检 UTC 05:50:30、本地 +08 为 13:50:30，两端日期均为 2026-11-19；合成页面固定查看日期 2026-11-16。[截图与交互记录](../../tools/.cache/phase0/1c-batch1/D4/) · [像素边界](../../tools/.cache/phase0/1c-batch1/D4/pixels.json)

### 批末全量首跑与受锁用例停点

D4 提交后的完整入口只运行一次。预检输出为 `DATE_PREFLIGHT 2026-11-19 2026-11-19 2026-11-19T05:57:29.620699+00:00`，本地 +08 为 13:57:29。沿用运行器的数据保护和时钟注入，全部测试使用临时目录与合成数据。

| 组 | 执行 | 通过 | 登记预期失败 | 未登记错误 |
|---|---:|---:|---:|---:|
| `test_*.py` | 164 | 164 | 0 | 0 |
| `browser*.py` | 169 | 163 | 4 | 2 |

首次结果为未登记失败 2、已知差异 4、意外通过 0、缺失登记 0、退出码 1。Node 与 smoke 均退出 0，40 张截图无页面错误。CSP 应用／查看器内部／浏览器生成样式为 0/0/3，截图单项为 0/0/0。源码分段与既有冻结检查完成；自动诊断单测各跑一遍。导入预览普通用例通过。[全量输出](../../tools/.cache/phase0/1c-batch1/full-first.log) · [结果快照](../../tools/.cache/phase0/1c-batch1/full-first-results.json)

| 受锁用例 | 首次错误 | 运行器内置单项诊断 |
|---|---|---|
| `browser_dashboard_headers.DashboardHeaders.test_dashboard_headings_counts_and_scope` | 登录后等待导航 4,000 ms 超时 | 通过 |
| `browser_workflow.WorkflowBrowser.test_editor_concurrent_update_is_not_overwritten` | 同一处 setUp 超时 | 通过 |

两例均在进入测试正文前退出，共用的回溯末端如下。此次运行没有得到标题、人数或并发编辑业务断言的失败值。超时根因待核实，不能由单项诊断通过推定。两例保留为未登记错误，停止第一批收尾。[两条完整原始回溯、计时及诊断](../../tools/.cache/phase0/1c-batch1/full-first-flakes.md)

```text
File "tests/browser_workflow.py", line 566, in setUp
    self.page.wait_for_selector('#nav a')
playwright._impl._errors.TimeoutError: Page.wait_for_selector: Timeout 4000ms exceeded.
Call log:
  - waiting for locator("#nav a") to be visible
```

第二批审批前需决定是否先用临时服务定位共同的导航就绪超时，以及下一批的职称统计是否保留当前快照分类契约。第二、三批均未实施。

## 首次闸门的登录导航超时诊断

首次全量的分类与退出码取自 `3499b30`。本轮诊断在纯文档提交 `79ef3f1` 之后开始，两者的应用、测试与运行器相同。首次全量的 stdout/stderr、FLAKES 和 RESULTS 快照保持原样，另存了当次逐项执行日志；三个首跑文件的 SHA-256 见[校验记录](../../tools/.cache/phase0/1c-batch1/nav-diagnostic-20261119T061915Z/first-hashes.json)。

### 首次失败的时间与执行顺序

| 失败用例与 UTC 时间（本地 +08） | 全量 Python 序号／浏览器序号（从 1 起） | 紧邻的上一条 → 下一条 |
|---|---|---|
| `DashboardHeaders.test_dashboard_headings_counts_and_scope`，06:02:56.687（14:02:56.687） | 176/333，12/169 | `CSPTour.test_whole_application` → `DashboardHeaders.test_responsive_header_geometry_and_synthetic_screenshots` |
| `WorkflowBrowser.test_editor_concurrent_update_is_not_overwritten`，06:09:35.870（14:09:35.870） | 276/333，112/169 | `WorkflowBrowser.test_edit_confirmation_saving_blocks_duplicate_and_escape` → `WorkflowBrowser.test_editor_header_stays_visible_when_scrolled` |

顺序取自当次 unittest 日志。浏览器组之前有 164 个 `test_*.py` 用例。两次公共 setUp 均在登录点击返回后等待导航。首跑日志在第一个错误前有 CSP 巡检输出，之后是浏览器组汇总；没有和两次超时对应的服务端 traceback、断链日志或警告。应用 `server.py:144–146` 屏蔽常规请求日志，首跑也未采集逐请求网络时序，因此无法据此还原具体请求是否到达或何时返回。[逐项顺序](../../tools/.cache/phase0/1c-batch1/nav-diagnostic-20261119T061915Z/first-browserall.py.log)

| 首次快照 | goto / fill / click / wait_for_selector / setUp 总计（秒） | Chrome / Node / Python / Pythonw 进程数 | 可读取的最高累计 CPU |
|---|---|---|---|
| 标题用例 | 0.236 / 0.062 / 1.055 / 4.014 / 6.524 | 37 / 4 / 2 / 2 | chrome PID 12416，2794.266 秒 |
| 并发编辑用例 | 0.302 / 0.050 / 0.812 / 4.016 / 6.426 | 35 / 4 / 2 / 2 | chrome PID 12416，2815.766 秒 |
| 11 月 18 日 09:28:02 +08 导入预览首败 | 仅记录 setUp 总计 1.471 秒，失败发生在测试正文 | 34 / 4 / 2 / 2 | chrome PID 12416，382.859 秒 |

快照只包含采样时仍存在的进程和可读的累计 CPU 秒，无法推算故障瞬间的 CPU 使用率。三项分别出自[本批首败](../../tools/.cache/phase0/1c-batch1/full-first-flakes.md)和[导入首败](../phase2/2.2_FULL_GATE_FAILURE.md)。

### E01 请求路径复核

以下 `server.py` 行号对应 `9beb2f4`，与本次 HEAD 一致。

- **分类**。`92–99` 先捕获套接字流操作的 `OSError`，仅将 `BrokenPipeError`、`ConnectionAbortedError`、`ConnectionResetError`（含其子类），或带 `winerror` 10053／10054 的 `OSError` 转为 `ClientDisconnected`。其他 `OSError` 原样抛出。普通 `TimeoutError`（含 `socket.timeout`）、`ConnectionRefusedError` 及其他 `ConnectionError` 不因类型自动匹配。`104–109` 另将指定大小的正文短读（含提前 EOF）视为断链；`readline` 读到空请求行由标准库关闭。
- **关闭**。`120–128` 每个请求暂时包装 rfile/wfile，捕获 `ClientDisconnected` 后设置 `close_connection = True`，finally 恢复原流，函数结束。GET/JSON POST 的 `254,355` 显式上抛。Python 3.11 的 `http/server.py:432–438` 只在标志为假时读下一请求。`socketserver.py:749–757,811–820` 在 finally 收尾并关闭流，`684–695,507–519` 再 shutdown/close 套接字。E01 没有吞掉断链后继续等待下一请求的分支。尚未返回的阻塞读与捕获后的关闭是两个不同阶段。
- **未知异常和日志**。普通 GET/JSON POST 的兜底 `255,356` 尝试返回 500，`144–146` 使常规 HTTP 日志静默。未被处理器捕获的异常由 `socketserver.py:690–695,371–382` 打印 traceback 并关闭，此路径不能保证再返回错误响应。原生表单的 `187–190` 对列明异常返回对应 303；其他异常可上抛。标准库 `http/server.py:426–430` 对逃出业务处理的普通读写超时设置关闭标志，log_error 仍走本应用的静默日志。因此不能保证每个未知异常都既有日志又有错误响应。
- **setUp 的请求**。`tests/browser_workflow.py:563–566` 点击原生表单（`static/login.html:12`）后等导航。POST `/auth/login` 经 `296–299,169–190` 读表单、验证并发 303；JSON `/api/auth/login` 是另一入口（`313,321–323`）。随后 GET 页面及静态文件经过 `246–250`，GET `/api/state` 经 `217–219,227`，发送经 `147–157`。上述请求都经过 `120–128` 的套接字包装。首跑证据尚不能将导航超时归因于其中任何一步。

### 对照方法

A、B 使用 `79ef3f1` 工作树；C、D 使用从 `d51f709` 用 git archive 导出的完整树。每个目标样本使用新的项目 venv Python 进程、新 Chromium、新临时目录和该树自带的测试、数据隔离、时钟、CSP 及 setUp 计时逻辑。每次在独立的浏览器上下文核对 Python 与 Chromium 日期，之后才执行目标。A、C 串行运行且不加实验负载；B、D 额外运行三个独立 Playwright 进程，各用临时合成库连续执行既有的人员构成、轮转名单、启用科室名单测试。进程先通过一次测试，三个均就绪后才开始目标取样。正常桌面程序照常运行。

单项每组每例固定 30 次。顺序实验复用原运行器的 collect、TrackingResult 与 unittest 执行方式，按原全量中两个模块的相对顺序整组执行，截图转入临时目录。实验只记每个计划样本的首次结果，原测试、4,000 ms 超时、预期失败登记均沿用所在树原文。[逐次记录与日期预检](../../tools/.cache/phase0/1c-batch1/nav-diagnostic-20261119T061915Z/)

### 四组独立样本

11 月 19 日共 240 个目标样本，逐次启动 Python 和 Chromium；240 个临时目录均不同。各次 Python 与 Chromium 日期均为 2026-11-19。每个用例每组 30 次，表内最短、最长值为原运行器计量的 setUp 总耗时。

| 组 | 用例 | 失败／样本 | 起止 UTC | 起止 +08 | setUp 范围（秒） |
|---|---|---:|---|---|---:|
| A | 标题 | 0/30 | 06:20:26–06:28:38 | 14:20:26–14:28:38 | 2.240–3.239 |
| A | 并发编辑 | 0/30 | 06:20:34–06:28:46 | 14:20:34–14:28:46 | 2.233–3.084 |
| B | 标题 | 0/30 | 06:28:56–06:37:03 | 14:28:56–14:37:03 | 2.242–2.816 |
| B | 并发编辑 | 0/30 | 06:29:04–06:37:12 | 14:29:04–14:37:12 | 2.260–2.734 |
| C | 标题 | 0/30 | 06:37:17–06:45:27 | 14:37:17–14:45:27 | 2.296–2.947 |
| C | 并发编辑 | 0/30 | 06:37:25–06:45:35 | 14:37:25–14:45:35 | 2.232–3.105 |
| D | 标题 | 0/30 | 06:45:44–06:53:51 | 14:45:44–14:53:51 | 2.242–2.686 |
| D | 并发编辑 | 0/30 | 06:45:52–06:54:00 | 14:45:52–14:54:00 | 2.220–2.742 |

B 组三进程各完成 93、93、93 项；D 组三进程各完成 93、93、93 项，负载用例全部通过。四组均无失败样本，故没有新的失败 setUp 耗时或回溯。首次全量的两条回溯继续保留。

### 首次回溯

两项登录超时见首次全量；基线顺序第一轮另有一项正文中的点击超时。该用例 setUp 用时 2.447 秒，其中导航等待 0.288 秒，随后在第 826 行刷新并切换表格时，第 701 行等待 `[data-cockpit-mode=table]` 超过 4,000 ms。发生时间为 07:10:35 UTC／15:10:35 +08。此次与登录导航超时分别统计。

<details><summary>browser_dashboard_headers.DashboardHeaders.test_dashboard_headings_counts_and_scope · 2026-11-19T06:02:56.686845+00:00</summary>

```text
Traceback (most recent call last):
  File "C:\Users\Administrator\AppData\Local\Programs\Python\Python311\Lib\unittest\case.py", line 57, in testPartExecutor
    yield
  File "C:\Users\Administrator\AppData\Local\Programs\Python\Python311\Lib\unittest\case.py", line 619, in run
    self._callSetUp()
  File "D:\create\medical-admin-platform\tools\phase0_diagnostics.py", line 46, in setup
    try: return original(test)
                ^^^^^^^^^^^^^^
  File "C:\Users\Administrator\AppData\Local\Programs\Python\Python311\Lib\unittest\case.py", line 576, in _callSetUp
    self.setUp()
  File "D:\create\medical-admin-platform\tests\browser_workflow.py", line 566, in setUp
    self.page.wait_for_selector('#nav a')
  File "D:\create\medical-admin-platform\tools\phase0_diagnostics.py", line 53, in call
    try: return original(obj, *args, **kwargs)
                ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "D:\create\medical-admin-platform\.venv\Lib\site-packages\playwright\sync_api\_generated.py", line 21370, in wait_for_selector
    self._sync(
  File "D:\create\medical-admin-platform\.venv\Lib\site-packages\playwright\_impl\_sync_base.py", line 111, in _sync
    return task.result()
           ^^^^^^^^^^^^^
  File "D:\create\medical-admin-platform\.venv\Lib\site-packages\playwright\_impl\_page.py", line 431, in wait_for_selector
    return await self._main_frame.wait_for_selector(**locals_to_params(locals()))
           ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "D:\create\medical-admin-platform\.venv\Lib\site-packages\playwright\_impl\_frame.py", line 395, in wait_for_selector
    await self._channel.send(
  File "D:\create\medical-admin-platform\.venv\Lib\site-packages\playwright\_impl\_connection.py", line 78, in send
    return await self._connection.wrap_api_call(
           ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "D:\create\medical-admin-platform\.venv\Lib\site-packages\playwright\_impl\_connection.py", line 636, in wrap_api_call
    raise rewrite_error(error, f"{parsed_st['apiName']}: {error}") from None
playwright._impl._errors.TimeoutError: Page.wait_for_selector: Timeout 4000ms exceeded.
Call log:
  - waiting for locator("#nav a") to be visible
```

</details>

<details><summary>browser_workflow.WorkflowBrowser.test_editor_concurrent_update_is_not_overwritten · 2026-11-19T06:09:35.869754+00:00</summary>

```text
Traceback (most recent call last):
  File "C:\Users\Administrator\AppData\Local\Programs\Python\Python311\Lib\unittest\case.py", line 57, in testPartExecutor
    yield
  File "C:\Users\Administrator\AppData\Local\Programs\Python\Python311\Lib\unittest\case.py", line 619, in run
    self._callSetUp()
  File "D:\create\medical-admin-platform\tools\phase0_diagnostics.py", line 46, in setup
    try: return original(test)
                ^^^^^^^^^^^^^^
  File "C:\Users\Administrator\AppData\Local\Programs\Python\Python311\Lib\unittest\case.py", line 576, in _callSetUp
    self.setUp()
  File "D:\create\medical-admin-platform\tests\browser_workflow.py", line 566, in setUp
    self.page.wait_for_selector('#nav a')
  File "D:\create\medical-admin-platform\tools\phase0_diagnostics.py", line 53, in call
    try: return original(obj, *args, **kwargs)
                ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "D:\create\medical-admin-platform\.venv\Lib\site-packages\playwright\sync_api\_generated.py", line 21370, in wait_for_selector
    self._sync(
  File "D:\create\medical-admin-platform\.venv\Lib\site-packages\playwright\_impl\_sync_base.py", line 111, in _sync
    return task.result()
           ^^^^^^^^^^^^^
  File "D:\create\medical-admin-platform\.venv\Lib\site-packages\playwright\_impl\_page.py", line 431, in wait_for_selector
    return await self._main_frame.wait_for_selector(**locals_to_params(locals()))
           ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "D:\create\medical-admin-platform\.venv\Lib\site-packages\playwright\_impl\_frame.py", line 395, in wait_for_selector
    await self._channel.send(
  File "D:\create\medical-admin-platform\.venv\Lib\site-packages\playwright\_impl\_connection.py", line 78, in send
    return await self._connection.wrap_api_call(
           ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "D:\create\medical-admin-platform\.venv\Lib\site-packages\playwright\_impl\_connection.py", line 636, in wrap_api_call
    raise rewrite_error(error, f"{parsed_st['apiName']}: {error}") from None
playwright._impl._errors.TimeoutError: Page.wait_for_selector: Timeout 4000ms exceeded.
Call log:
  - waiting for locator("#nav a") to be visible
```

</details>

<details><summary>browser_workflow.WorkflowBrowser.test_overview_uses_card_scroll_for_all_departments · 2026-11-19T15:10:35.095405+08:00</summary>

```text
Traceback (most recent call last):
  File "C:\Users\Administrator\AppData\Local\Programs\Python\Python311\Lib\unittest\case.py", line 57, in testPartExecutor
    yield
  File "C:\Users\Administrator\AppData\Local\Programs\Python\Python311\Lib\unittest\case.py", line 623, in run
    self._callTestMethod(testMethod)
  File "C:\Users\Administrator\AppData\Local\Programs\Python\Python311\Lib\unittest\case.py", line 579, in _callTestMethod
    if method() is not None:
       ^^^^^^^^
  File "D:\create\medical-admin-platform\tools\.cache\phase0\1c-batch1\nav-diagnostic-20261119T061915Z\d51f709\tests\browser_workflow.py", line 826, in test_overview_uses_card_scroll_for_all_departments
    self.page.reload();self.overview_table()
                       ^^^^^^^^^^^^^^^^^^^^^
  File "D:\create\medical-admin-platform\tools\.cache\phase0\1c-batch1\nav-diagnostic-20261119T061915Z\d51f709\tests\browser_workflow.py", line 701, in overview_table
    self.page.locator('[data-cockpit-mode=table]').click()
  File "D:\create\medical-admin-platform\tools\.cache\phase0\1c-batch1\nav-diagnostic-20261119T061915Z\d51f709\tools\phase0_diagnostics.py", line 53, in call
    try: return original(obj, *args, **kwargs)
                ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "D:\create\medical-admin-platform\.venv\Lib\site-packages\playwright\sync_api\_generated.py", line 11021, in click
    self._sync(
  File "D:\create\medical-admin-platform\.venv\Lib\site-packages\playwright\_impl\_sync_base.py", line 111, in _sync
    return task.result()
           ^^^^^^^^^^^^^
  File "D:\create\medical-admin-platform\.venv\Lib\site-packages\playwright\_impl\_locator.py", line 174, in click
    return await self._frame._click(self._selector, strict=True, **params)
           ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "D:\create\medical-admin-platform\.venv\Lib\site-packages\playwright\_impl\_frame.py", line 598, in _click
    await self._channel.send("click", self._timeout, locals_to_params(locals()))
  File "D:\create\medical-admin-platform\.venv\Lib\site-packages\playwright\_impl\_connection.py", line 78, in send
    return await self._connection.wrap_api_call(
           ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "D:\create\medical-admin-platform\.venv\Lib\site-packages\playwright\_impl\_connection.py", line 636, in wrap_api_call
    raise rewrite_error(error, f"{parsed_st['apiName']}: {error}") from None
playwright._impl._errors.TimeoutError: Locator.click: Timeout 4000ms exceeded.
Call log:
  - waiting for locator("[data-cockpit-mode=table]")
```

</details>

### 顺序复现与判定

每轮按原全量相对顺序跑标题模块 2 项、工作流模块 99 项。四轮共 404 项，原先的两个目标用例在四轮中均通过。日期预检两端每轮均为 2026-11-19。

| 轮次 | 预检 UTC | 起止 UTC | 起止 +08 | 执行 | 公共导航超时 | 其他错误 |
|---|---|---|---|---:|---:|---:|
| HEAD-order-1 | 06:54:07 | 06:54:04–07:00:04 | 14:54:04–15:00:04 | 101 | 0 | 0 |
| HEAD-order-2 | 07:00:08 | 07:00:05–07:05:58 | 15:00:05–15:05:58 | 101 | 0 | 0 |
| BASE-order-1 | 07:06:01 | 07:05:59–07:11:58 | 15:05:59–15:11:58 | 101 | 0 | 1 |
| BASE-order-2 | 07:12:56 | 07:12:53–07:18:50 | 15:12:53–15:18:50 | 101 | 1 | 0 |

基线第二轮的 `browser_workflow.WorkflowBrowser.test_dashboard_beds_open_count_basis_before_number_details` 在 07:14:39 UTC／15:14:39 +08 出现与首次全量相同的 setUp 回溯。goto／fill／click 为 0.311／0.049／0.763 秒，导航等待 4.019 秒，setUp 总计 6.280 秒。

<details><summary>基线第二轮首次回溯</summary>

```text
Traceback (most recent call last):
  File "C:\Users\Administrator\AppData\Local\Programs\Python\Python311\Lib\unittest\case.py", line 57, in testPartExecutor
    yield
  File "C:\Users\Administrator\AppData\Local\Programs\Python\Python311\Lib\unittest\case.py", line 619, in run
    self._callSetUp()
  File "D:\create\medical-admin-platform\tools\.cache\phase0\1c-batch1\nav-diagnostic-20261119T061915Z\d51f709\tools\phase0_diagnostics.py", line 46, in setup
    try: return original(test)
                ^^^^^^^^^^^^^^
  File "C:\Users\Administrator\AppData\Local\Programs\Python\Python311\Lib\unittest\case.py", line 576, in _callSetUp
    self.setUp()
  File "D:\create\medical-admin-platform\tools\.cache\phase0\1c-batch1\nav-diagnostic-20261119T061915Z\d51f709\tests\browser_workflow.py", line 566, in setUp
    self.page.wait_for_selector('#nav a')
  File "D:\create\medical-admin-platform\tools\.cache\phase0\1c-batch1\nav-diagnostic-20261119T061915Z\d51f709\tools\phase0_diagnostics.py", line 53, in call
    try: return original(obj, *args, **kwargs)
                ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "D:\create\medical-admin-platform\.venv\Lib\site-packages\playwright\sync_api\_generated.py", line 21370, in wait_for_selector
    self._sync(
  File "D:\create\medical-admin-platform\.venv\Lib\site-packages\playwright\_impl\_sync_base.py", line 111, in _sync
    return task.result()
           ^^^^^^^^^^^^^
  File "D:\create\medical-admin-platform\.venv\Lib\site-packages\playwright\_impl\_page.py", line 431, in wait_for_selector
    return await self._main_frame.wait_for_selector(**locals_to_params(locals()))
           ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "D:\create\medical-admin-platform\.venv\Lib\site-packages\playwright\_impl\_frame.py", line 395, in wait_for_selector
    await self._channel.send(
  File "D:\create\medical-admin-platform\.venv\Lib\site-packages\playwright\_impl\_connection.py", line 78, in send
    return await self._connection.wrap_api_call(
           ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "D:\create\medical-admin-platform\.venv\Lib\site-packages\playwright\_impl\_connection.py", line 636, in wrap_api_call
    raise rewrite_error(error, f"{parsed_st['apiName']}: {error}") from None
playwright._impl._errors.TimeoutError: Page.wait_for_selector: Timeout 4000ms exceeded.
Call log:
  - waiting for locator("#nav a") to be visible
```

</details>

**按约定判定为既有间歇问题。** 当前和基线在两个单项用例的空闲及三进程负载条件下均为 0/30。完整模块顺序中的同形态导航超时分别为 0/202、1/202。基线在 E01、D1、D4 之前已出现同一公共 setUp 错误，当前对照未显示本批新增或更高的复现率。分组实验没有证明并发负载是直接诱因，也没有证明问题已解决。基线第一轮的正文超时另计。诊断未触发提交二分，符合一次全量复跑的前提。

### 唯一一次全量复跑

在完成 240 个目标样本及四轮模块顺序实验后，按既有间歇问题的判定执行一次完整入口。复跑前两端日期均为 2026-11-19，预检 UTC 07:19:36.245，本地 +08 为 15:19:36.245。

| 第一批全量 | 未登记错误 | 已知差异 | 意外通过 | 缺失登记 | CSP 应用违规 | 退出码 |
|---|---:|---:|---:|---:|---:|---:|
| 首次（3499b30） | 2 | 4 | 0 | 0 | 0 | 1 |
| 唯一一次复跑（79ef3f1，应用与测试相同） | 0 | 4 | 0 | 0 | 0 | 0 |

复跑 `test_*.py` 164/164 通过；浏览器 169 项中 165 项通过，4 项按原登记预期失败。原两条超时用例本次均普通通过，复跑没有诊断重试。Node、smoke、源码与冻结保护通过，40 张截图无页面错误，CSP 应用／查看器内部／浏览器生成样式为 0/0/3。首跑三个归档文件的 SHA-256 与诊断前逐一相同。结论为复跑满足本次门槛，首次失败仍保留；根因未定位。

[首次输出](../../tools/.cache/phase0/1c-batch1/full-first.log) · [复跑输出](../../tools/.cache/phase0/1c-batch1/nav-diagnostic-20261119T061915Z/full-rerun.log) · [独立复跑快照](../../tools/.cache/phase0/1c-batch1/nav-diagnostic-20261119T061915Z/rerun-RESULTS-all.json)

**D5 上线前核对（2026-11-23）**　用户口头确认，病区管理中不存在停用但仍挂床位的病区。日期依据当日预检，Python 与 Chromium 均为 2026-11-23（10:15:46 +08）。

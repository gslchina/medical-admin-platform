# Phase 1C · 数据层只读盘点

**基准：** `overhaul`，`d51f709f04fcc8cef93e04bddd088e9c731ad978`。下列源码行号以此提交为准；[原差异登记](../DISCREPANCIES.md)的表格行号指 Phase 0 基线。依据 [Master Spec v2](../MASTER_SPEC_v2.md) §5.5、§6.4、§7 的 1C 行、§8、§9 D5、A4.5／A4.6；[Phase 2 收尾](../phase2/PHASE2_RESULTS.md)是上一轮闸门证据。本次仅读源文件、测试源码、Git 元数据和文档，未启动应用、访问 8765、接触私有文件或执行测试。以下金样本结果是历史记录或当前断言，不是本轮实测。

## 1. 开放床位与职称差异

- **读侧 DIFF-D1（A14／A17／A18）**：`medical_admin/db.py:335` 的 `Store.bed_summary` 遍历所有病区，未判定 `status == '启用'`。每个病区按数量台账取 `allocations.count`，否则数 `beds`；保留台账／明细核对值而不相加，包含机动组。`Store.view`（`db.py:301`、`:316`、`:327`）将同一批组用于开放总数、科室床位及住院位置；核定数从 `settings` 单例独立读取。首页在 `medical_admin/static/app.js:169` 补机动／其他归属、算百分比，分配汇总在 `app.js:847`，`medical_admin/excel.py:170` 的床位报告同样消费 `bed_summary`。因此错误的组会同时污染总数、下钻、比例及报告。历史合成样本开放 19 而目标 12，A 科 13 而目标 6（`docs/DISCREPANCIES.md:44`）。`tools/make_fixture_db.py:82` 只在合成库中制造停用仍挂台账的旧状态；当前写入路径本来不允许。
- **写侧 D5（不是 DIFF-D5）**：`medical_admin/schema.py:48` 的床位／台账以病区 ID 为必填引用；`db.py:160` 的通用引用校验拒绝活动引用指向停用病区，数量为零的关联行也没有豁免；`db.py:212` 锁定写入并校验 revision，`db.py:248` 校验所有生效边界（含未来）。另一个重要调用者是 `db.py:235` 的数量台账→明细切换校验，使用原始台账／明细不符判据；不能直接吞掉这条写入路径的病区组。停用状态应只过滤统计，不删除历史明细或放宽保存校验。
- **DIFF-D4（A19／A20）**：`medical_admin/static/app.js:783` 用 `p.grade || '待补充'` 分类，未知非空旧值落不到任何格；`app.js:191` 以在职数减待补充得到 G，导致旧值被错计入 G。点击在 `app.js:239` 再按原 grade 过滤；科室图、明细在 `app.js:146`、`:249`、`:785` 复用这段分类，Excel 科室报告在 `medical_admin/excel.py:166` 独立重复。新写入的五档选择在 `medical_admin/schema.py:45` 并由 `medical_admin/db.py:96` 校验；`db.py:73` 的历史快照直接读取旧载荷，故修正读侧分类即可，不必覆写未知原值。合法“未定级”是单独一档，不等于待补充。

### 当前登记的六个用例

活动登记见 `tests/phase0_known_differences.json:11`。表中类名与方法名按当前源码，断言既定。

| 差异 | 用例 | 目标 |
|---|---|---|
| DIFF-D1 | `tests/test_phase0_formulas.py:53`，`GoldenMedical.test_A14_D1_exclude_disabled_wards` | B＝12 |
| DIFF-D1 | `tests/test_phase0_formulas.py:57`，`GoldenMedical.test_A17_D1_department_beds_exclude_disabled` | 父级 A（含子科）＝6 |
| DIFF-D1 | `tests/browser_phase0_formulas.py:95`，`GoldenBrowser.test_A18_D1_bed_full_list_and_denominator` | 首页卡头显示 12 张 |
| DIFF-D1 | `tests/browser_phase0_formulas.py:99`，`GoldenBrowser.test_A18_D1_full_list_sum` | 首页独立逐行相加＝12 |
| DIFF-D1 | `tests/browser_phase0_formulas.py:104`，`GoldenBrowser.test_A17_D1_bed_share_denominator` | A 的 6／12＝50.0% |
| DIFF-D4 | `tests/browser_phase0_formulas.py:130`，`GoldenBrowser.test_A19_A20_D4_unknown_legacy_grade_is_missing` | 仅改合成旧人的 grade 后，G 从 7 降到 6 |

## 2. KPI 数值和名单目前是否同源

| 口径 | 后端／导出 | 界面数值与名单 | 判断 |
|---|---|---|---|
| 在职、返聘、医生／医技、在岗、轮转、启用科室 | `medical_admin/db.py:267` 派生当前科室及轮转标签，`:300`／`:328` 求总数；`medical_admin/schema.py:11`、`:14` 提供在职／业务科室谓词；`medical_admin/excel.py:153` 独立挑当前轮转阶段与导出人员 | `medical_admin/static/app.js:39` 取 `stats` 再算在岗和在岗轮转，`:165` 算构成比例；`:236`、`:456`、`:464`、`:584` 分别重滤返聘、在岗轮转、在职／在岗路由、启用科室等；医生／医技暂无入口 | 部分共用事实，不是统一名单。辅助在岗轮转和总轮转不能混用 |
| 脱岗、近期安排 | `db.py:288` 派生当前状态、脱岗和预计返回，`:319`、`:323` 后按人去重得计数 | `app.js:480` 再筛脱岗、活动类别及到期，`:560` 过滤返回名单；`:192` 和 `:241` 分别算未来 30 天轮转结束数和下钻阶段 | 重复，前端组合多条安排，按人去重与按活动行不能混同 |
| 科室范围、职称 | `db.py:302` 求当前科室和后代的成员及床位；`:311`／`:312` 的进修 ID 与数字已经同源（正式归属，按 D6 不开 UI）；`excel.py:161` 另算成员、等级和返聘 | `app.js:146`、`:309`、`:782` 等重新投影人员，等级在 `:783`、`:239` 分算 | 有共享 `scope_department_ids`，还没有通用成员／职称名单 selector |
| 开放床位 | `db.py:301`／`:318`／`:328` 及 `excel.py:172` 共用病区×科室组 | `app.js:170` 求首页类别与占比，`:784` 另联病区／床号，`:847` 直接画汇总 | 基础组同源，首页归类／百分比与下钻映射未集中；数量模式的数不能用床号 ID 个数替代 |
| 办公四 KPI、督办／日历 | `medical_admin/office.py:13`–`:20` 返回同一读事务的原始 items、附件元数据及 revision，没有 KPI selector | `medical_admin/static/office.js:26`–`:34` 按本机今天计算四数，`:39`、`:45`、`:51` 再做列表、催收及日历；四 KPI 是非按钮 `section` | 数字和列表不全同源，DIFF-D3 点击缺口仍归 Phase 3.1；DIFF-D2、DIFF-D5 也不是本轮口径更动 |

医疗来自 `/api/state?date=D`（`medical_admin/server.py:181`）；办公 `/api/office`（`:180`）是当前态，`office.js:24` 另取今天的医疗快照用于引用／联系人。医疗 D 与办公 T 不得混用；不要把筛选、排序、百分比取整等呈现操作误当成新增业务公式。

## 3. 楼幢字段和 ID 改造影响面

| 层 | 当前实现与影响 |
|---|---|
| 存储及兼容性 | `medical_admin/schema.py:43`、`:47`：楼幢有实体 ID，`wards.building` 却是必填名称文本，不是 `ref`。载荷在 `medical_admin/db.py:54`、`:73` 的医疗版本表中，不能只改最新病区行；生效日、ID、seq 和未来版本均须保留。 |
| 约束及映射 | `db.py:131` 的床号按“楼幢文字＋床号”唯一；`:141` 按名查楼、检查已找到楼幢的楼层和启用关系，**未找到时跳过楼层／楼状态检查**（兼容未建楼、旧层等）。`:231` 扫描全部病区历史，拒绝被引用楼幢直接改名。转 ID 必须列未知／别名／同名与生效冲突；不能自动创建楼、按今天名称回填全部历史，也不能顺手放开改名。 |
| 服务投影及界面 | `db.py:317` 拼住院位置；`medical_admin/server.py:173`／`:181`／`:182` 暴露 schema、快照、历史。 `medical_admin/static/app.js:254`、`:306`、`:414`、`:615`、`:789` 渲染位置；`:584`、`:598` 按楼名搜／筛；`:626`／`:688` 用楼名作为表单选项及楼层联动；`:705` 列位置；`:817`／`:825` 渲染详情和历史；`:771` 的确认差异按 schema 翻译引用。Excel、页面、搜索和位置应显示名称而非裸 ID；科室 `locations` 是独立自由文本，不随病区迁移。 |
| Excel 与恢复 | `medical_admin/excel.py:10`、`:94` 已有引用字段的名称⇄ID 机制；`:108` 按当前病区的楼幢文字消歧床号，`:170` 报告直出楼名。`medical_admin/server.py:209` 的恢复只接受 schema 1–4，校验每个边界。改版本需同步兼容受控恢复，不绕开检查，也不串用 Excel、旧办公 JSON 和完整备份三条路径。 |
| 冻结回归 | `tests/test_buildings.py:21`、`:37`、`:47`、`:55` 有未建楼和旧楼层；`tests/test_workflows.py:16`、`tests/test_department_rollup.py:58`、`tests/browser_workflow.py:1457`／`:1818` 也有只填名称的样本；`browser_workflow.py:840` 及 `tests/browser_smoke.py:85` 使用名称选项。这些是接口、兼容语义与冻结风险，不能为迁移悄改样件。 |

## 4. 版本、迁入与时间

- **已有 SQLite schema（不是独立办公版本）**：`medical_admin/db.py:36`–`:66` 用 `meta.schema`（`schema` 键，现为 4），1–3→4 先 `Connection.backup` 完整备份，再列建表、更新 marker 并写通用 `audit`；这条既有路径不是新迁移脚本已具备整套幂等／原子保证的证据。`db.py:370` 提供完整备份，`medical_admin/server.py:209`–`:235` 将已校验候选的医疗版本／审计和办公内容拷到既有结构的事务中，而不是原封恢复所有 `meta`。源码未见 `office_schema_version`、专用迁移日志、逐行楼幢映射入口；办公仅在 `medical_admin/office.py:136` 懒建 `office_items`，`:141` 恢复时归一化和校验附件关联。
- **旧办公迁入已有预览动作，不等于新 API 已齐备**：`medical_admin/static/office.js:106` UI 已先调用 `POST /api/office` 的 `action=preview` 再确认；`medical_admin/server.py:284` 此路由在派发前可能触发每日备份。`medical_admin/office.py:76` 识别 JSON v1、限 1–5000、要求稳定 ID，`:92`–`:102` 在 `BEGIN IMMEDIATE` 校验 revision／内容冲突，预览只返回 count、added、matched、items、revision；没有专用只读路由、逐行待匹配与冲突报告。首个无效项会中止；名称匹配只看唯一正式名称，未排除停用，未匹配留文字；缺 `targets` 会被 `:54`–`:56` 拒绝，不会自动给名单。现先验证来件内部的父图（`:67`、`:87`），再验证合并图（`:135`）；同内容虽逻辑不新增，现实现仍重写办公行并记审计（`:136`–`:140`）。`tests/test_office.py:19`／`:57` 已固定预览不落业务数据、重复迁入与冲突等兼容点，重复导入后的 revision 在 `:26`–`:28` 被依赖。Excel 预览是 `server.py:290` 的另一接口，不是旧办公预览。
- **时间现状**：`medical_admin/db.py:66`、`:245`、`:252`、`:358` 的升级、版本、审计／撤销使用不带偏移的本机 `datetime.now().isoformat(timespec='seconds')`；`medical_admin/office.py:96`、`:110`、`:117`、`:127`、`:139` 的备注、收件、办结、审计同样如此；`medical_admin/attachments.py:90`–`:98` 的 uploaded、随附件收件及审计亦同。现有 `fromisoformat` 校验兼容多种输入，不证明新写入已有偏移；`office.js:32` 的“本月已办结”仍按字符串月份前缀。有效日、截稿日、报送日是日期，备份文件名是命名，不当成待改时间戳。测试既有时钟 `tests/phase0_support.py:13`、`:35` 明确区分推进的 +08 时钟和固定金样本时钟。

## 5. E01：客户端中断

已登记的合成浏览器导航／关闭曾出现 Windows `ConnectionAbortedError`（10053），历史记录也见 10054；未导致当次 unittest 失败（`docs/DISCREPANCIES.md:173`、`docs/phase1/1A_RESULTS.md:35`、`docs/phase2/2.3_SINGLE_ROW_VISUAL_CHECKPOINT.md:60`）。源码路径：`medical_admin/server.py:97` 写响应头，`:111` 写响应体；`:208` 与 `:309` 广泛捕获异常并可能在连接已断后再发 500。Host 拒绝、原生登录和部分错误响应还可在这些分支之外写 socket。流式恢复的临时副本由 `:236`–`:248` 的 `finally` 清除；POST 在 `:304` 才发送已完成事务的结果，断开不等于已提交事务可回滚。

**拟定离线复现，不在本轮运行：** 只在新测试内对合成 handler 注入一次响应头或响应体写入失败（替换本测试的 `wfile`，直接抛已知断连异常，不访问网络中的运行实例）；记录写入次数、异常输出和临时库 revision，另用合成 `rfile` 模拟提前 EOF。覆盖连接断开前未提交、写回应时已经提交、后续独立请求仍成功、真正的文件／数据库错误仍报告。可引用现有 `tests/test_restore_cleanup.py:18` 的临时恢复测试做回归，不触碰真实服务。

## 6. Phase 2 耦合与实施前门禁

- **首页**：`medical_admin/static/app.js:420` 防止旧日期响应覆盖新选择；三卡以相同日期的 `data/stats/bed_summary` 绘制（`:169`–`:194`）。只换数据来源，保留既有标题、DOM 标识、点击及返回路径、床位数居中、宽度和净空断言（`tests/browser_workflow.py:192`、`tests/browser_home_single_row_pressure.py:14`）。D1/D4 会真实改变异常旧样本的数，不用改 CSS 固定大小。
- **通讯录**：`medical_admin/static/app.js:452` 用同一快照的 `people.current_department`、号码、引用和在职派生做合成条目；`medical_admin/server.py:187`–`:195` 与 `medical_admin/excel.py:117` 有导出／导入投影。 `medical_admin/static/contacts.js:2` 只是展示层，`:5`–`:34` 的焦点、抽屉和超时重试依赖 ID 与视图刷新；`office.js:43` 的号码查询走今天的 `officeView`。保持个人／公用、前导零、当前科室／正式归属区分、业务科室入口、历史查看日期、导出筛选与联系动作；不要顺手迁移通讯录逻辑。
- **部署边界**：当前仓库的静态资源在 `medical_admin/server.py:201`–`:204` 按请求从磁盘读取；若运行进程来自同一目录，将来直接改静态文件可能造成运行中旧服务与新脚本混用。实施前由用户确认隔离的源码验证路径；本次没有访问或改变运行实例。
- **保护**：`tools/run_phase0.py:154`–`:162` 冻结 B03 后的批准清单、原基线测试及四个历史文件；`:165`–`:179` 的应用改动允许集合仍是 Phase 1A／2（不含 `db.py`、`schema.py`、`office.py`、`excel.py` 与拟新增模块）。`git ls-tree baseline-before-overhaul -- tests/...` 证实两份金样本公式测试及已知差异 JSON 不在原基线，也不是 `:101` 的四项，但六个 expected failure 元数据仍需实施授权。去装饰器与移活动登记必须配对：`:78`–`:94` 拒绝 unexpected success、未登记预期失败及缺失。这里不允许改锁、基点或保护脚本，详见 [1C 计划](1C_PLAN.md)。

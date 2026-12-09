# Phase 4c · 病区与床位只读盘点

2026-12-09。分支 `overhaul`，盘点起点 `8dac866`。源码行号指盘点时的工作树。对路由和投影另核对了 HEAD，以识别未提交变化。本轮证据来自文档、源码、Git 历史、冻结登记及现有合成样张。

## 现状与评审输入

| 核对项 | 结果 |
|---|---|
| 1C 第三批 | **代码和合成验收已完成。** `2b3dcbc` 加入兼容层，`c3dc74a` 加入显式迁移，`f5a5812` 记录 2026-11-25 结案。v5 可用楼幢 ID 并返回当日显示名，兼容既有名称表单和 Excel。v4 仍有名称引用和未登记楼幢，目标环境是否切换 v5 未核实，真实库切换、部署和回退另行审批。[第三批实施记录](../phase1/1C_BATCH3_RESULTS.md) |
| 浏览布局例外 | **工作树已有同名条目**，位于 [差异登记 §病区与床位 · Phase 4c 浏览布局例外](../DISCREPANCIES.md#病区与床位--phase-4c-浏览布局例外)（盘点时第 202–206 行，尚未进 HEAD）。12 月 8 日批准的范围是页顶选楼、左病区目录、右常驻详情及复用原维护入口。配置仍在数据管理，归口单独确认。两张样张已打开核对，明细样张显示开放／已登记均为 36，数量样张显示 8／3，工作区内已有环图、图例和明细批量入口。[床位明细](ward-workspace-20261208/wards-1440.png) · [数量台账](ward-workspace-20261208/ward-quantity-1440.png) |
| 裸路由和投影 | HEAD 的 `#beds` 走完整台账，初始分段为床号。当前工作树的裸路由走双栏工作区，`renderWardWorkspace` 已读取 `medical_metrics.beds.by_ward`，分配仍取旧 `bed_summary`。HEAD 也已有首页读取 `medical_metrics.people` 的用法。4c 可形成首个以床位投影为主要来源的正式病区页面。首页总量读 `stats.beds`，业务一级、机动和其他归属仍用旧字段并在前端拼装。[路由](../../medical_admin/static/app.js#L633) · [工作区](../../medical_admin/static/app.js#L894) · [首页分布](../../medical_admin/static/app.js#L252) |
| 已知差异和门禁 | 1C 第三批结案历史为四项（D2、D3、D5、D6），12 月 3 日收口 D3、D5。现行冻结登记为 **两项预期失败 DIFF-D2、DIFF-D6，零项已知普通失败**。差异表顶部 A14／A17／A18 是原始盘点，后面的 DIFF-D1 关闭条目记录了开放从 19 调整为 12、核定仍为 10。运行器按失败分类统计，`specDifferences` 是另一个字段。第二批的 17 条是历史快照，当前 11 条 Phase 2 路径加 7 条后续路径，共 **18 条**，新增的一条是 `medical_admin/static/office.css`。[冻结登记](../../tests/phase0_known_differences.json) · [路径门禁](../../tools/run_phase0.py#L333) · [历史差异](../DISCREPANCIES.md#phase-1c-第三批--结案证据) |
| 深链依据 | Spec v2 §2.2 R2 要求 Phase 2 确定形式。检索 `docs/phase2/` 未找到已定协议。现有 bedContext 和科室返回主要靠内存。修订稿提出共享格式，等待批准。 |

## 旧交互盘点

列法沿用 [2.2 通讯录回归盘点](../phase2/2.2_REGRESSION_INVENTORY.md)。行号及实例见下节。计划落点均待实施审批。

| 旧元素／位置 | 旧选择器或属性 | 当前行为 | 对应既有测试及拟落点 |
|---|---|---|---|
| 顶栏及主导航 | `#asof`、`#today`、`nav a[href="#beds"]` | 查看日取同日快照，回今天，同名导航重入。历史请求有顺序保护。 | workflow 497、1142、1183、1570。7 项导航照旧，默认落点按 C1 审批。 |
| 裸路由头部及缺投影入口 | `#actions [data-tab=wards]`、缺投影时 `#content [data-tab=wards]` | 直达完整台账。缺投影时显示不可用状态。 | 工作树已有，缺专用冻结断言。工作区保留明确切换和降级。 |
| 工作区选楼、选病区、新建 | `[data-ward-building]`、`[data-ward-select]`、`[data-new=wards][data-building]`、无楼时 `[data-go="data/buildings"]` | 更新右栏、保留选中与焦点。新增预填可用楼幢。无楼进入维护。 | workflow 859 覆盖楼幢与楼层联动。工作区保留，配置动作使用同一楼幢入口。 |
| 工作区明细预览 | `#ward-bed-search`、`[data-select]`、`[data-detail=beds][data-id]`、`[data-detail=departments]`、`#ward-bulk[data-action=bulk]` | 搜床号、房间、科室。默认预览前 5 条，检索显示命中。床号／科室可点，勾选后能批量调科。 | 工作树新增交互缺专用冻结断言。保留搜索、选择及批调快捷入口，使用同一个批调处理器。 |
| 工作区数量、分配及动作 | `[data-bed-maintain][data-ward]`、`[data-edit=wards]`、`[data-action=bed-summary]`、图例内科室 `[data-detail=departments]` | 进入已登记床号或对应模式台账、编辑病区、全院汇总、点开科室。 | workflow 918、1499 为相邻契约。工作区用表格及数字，保留可点科室和动作。 |
| 完整台账切换 | `[data-go=beds]`、`[data-tab=wards\|beds\|allocations]`、`[data-action=bed-summary]` | 对应 `#beds/wards`、`#beds/beds`、`#beds/allocations`、`#beds/summary`。重选原床号分段可清临时范围。 | workflow 859、918、955，smoke 84–86，CSP 33–39。保留路由、切换及重选语义。 |
| 病区档案筛选 | `#search`、`#filter`、`#status-filter`、`#list-table [data-sort]` | 文字检索及楼幢、启停筛选，按列排序。行输出楼幢、楼层、名称、别称、统计依据与状态等现有字段。 | workflow 859、smoke 84–85。完整台账病区段，保留旧筛选和列。 |
| 床号筛选及选择 | `#search`、`#filter`、`#select-all`、`[data-select]`、`[data-list-page]`、`#row-count`、`[data-action=bulk]` | 查床号、关联值等，按病区筛选，有科室上下文时保留；全选、排序、翻页、勾选和调科。普通导出覆盖筛选全集。 | workflow 448、918、955、1570、1837，smoke 128–135，workbench 47。床号段保持。 |
| 数量台账筛选 | `#search`、`#filter`、`[data-sort]`、`[data-new=allocations]` | 按科室筛选，含机动，可新建或打开现有记录。 | workflow 859–896。数量段保留，重复病区＋科室仍由同一业务校验处理。 |
| 台账共用动作 | `[data-new]`、`[data-detail][data-id]`、`[data-edit][data-id]`、`[data-action=export]`、`[data-import]`、可点引用、空态新建 | 创建、详情、编辑、关联跳转，导出筛选命中项、按类型导入。 | workflow 791、859、1570，smoke 84–88。标准模板就地保留。 |
| 台账来自病区／科室 | `[data-action=clear-bed-context]`、`[data-return-department]` | 清范围；保留病区和直属科室，回到原科室，不把子科室改成父科室。 | workflow 448、955、1837 和本地 department_workspace 52。按原路径兼容并新增地址恢复。 |
| 分配汇总 | `#bed-summary`、`[data-detail=wards\|departments]`、`[data-bed-maintain][data-ward][data-department]`、`/api/report?kind=beds&date=…` | 同时显示开放、已登记、差异和依据；查看或维护定位原组；原链接导出同日全院。 | workflow 859、918、955，summary_cards 34，CSP 33–39。分配核对复用壳和语义。 |
| 旧楼幢维护 | `#data/buildings`、`[data-go="data/buildings"]`、移动端 `#data-section-picker`、通用 `#list-table` | 通过路由、按钮或选择器打开，检索、排序、增改、历史和 Excel。编辑中楼幢值变化重置楼层。 | smoke 71–73，CSP 33–39，workflow 859。配置复用同一实现，旧地址按 C3 处理。 |
| 核定与 Excel 交换 | `#data/exchange`、`[data-new=settings]`／`[data-edit=settings]`、`[data-import]`、`/api/export?entity=…&date=…` | 维护全院核定，按类型导入导出。 | CSP 33–39、workflow 791、test_buildings 35。核定归 4c，数据交换保留全院范围。 |
| 共享详情、编辑及记录历史 | `#detail`、`[data-close]`、`#detail-back`／`[data-detail-back]`、`#editor`、`[name=_effective]`、`#edit-preview`、`#edit-confirm-save`／`#edit-confirm-back`、`#record-history details`、`[data-revert]`、`[data-undo]` | 打开、返回关联详情、编辑、确认、撤销最近批次及历史纠错。保留退出保护和焦点归还。 | workflow 628–789、1183、1309、1570，smoke 124–127。共用单层抽屉及历史入口。 |
| 批量建床和调科 | `#bed-prefix`、`#bed-first`、`#bed-count`、`#bed-width`、`#bed-ward`、`#bed-dept`、`#bed-room`、`#bed-date`、`#bed-generate`；调科 `#bulk-dept`／`#bulk-date`／`#bulk-save` | 建床一次提交，调科有原生确认。保存包含实际生效日期，重号整批拒绝。 | smoke 86–88、128–135，workflow 1578–1583，CSP 40–43。是否调整建床预检见 C2，调科旧交互先保留。 |
| Excel 导入 | `#import-date`、`#import-sheet`、`#import-file`、`#import-preview`、`#import-confirm` | 查看文件、工作表、日期和导入预览，可取消；成功后更新记录。 | workflow 791、CSP 30、output_security 108。共用交换工具，4c 带入实体与范围。 |
| 首页床位入口与下钻 | `.stat[data-go="beds/summary"]`、`[data-cockpit-bed-summary]`、`[data-cockpit-mode=beds]`、`[data-overview-people=beds][data-department]`、`[data-bed-resource-count]` | 主卡进全院汇总；业务科室看本组。机动和其他归属的旧按钮均进全院汇总。 | workflow 246、266、814、918，summary_cards 34，公式 95–106。保持首页渲染和快捷入口，主卡进同日全院核对。 |
| 科室床位 | `[data-workspace-tab=beds]`、`[data-department-jump=beds]`、`[data-department-tab=beds]`、`[data-bed-ward]`、`[data-detail=beds\|wards]`、`[data-bed-maintain][data-return-scope]` | 看本科室（含适用下级）分组、打开床号或病区、去原所属范围调整，能返回。 | workflow 448、1086、1499、1512、1837。保留科室内只读投影，维护带日期、直属组与返回点。 |
| 首页全局搜索床号 | `#global-search`、`#search-include-inactive`、`[data-search-group=beds] [data-detail=beds]`、`[data-search-more]`、`[data-search-results-close]` | 按床号、楼幢、病区、别称等查，显示房间等现有摘要，点击在当前页打开床位详情。支持键盘、Escape、折叠和更多。 | 锁定 browser_search 20、70、107、168、178、222，search.test.js 13–21、83–87。4c-5 保留搜索结果和原位置，床号定向到统一抽屉。 |

## 受锁测试、业务回归与冲突

冻结依据为 `git ls-tree -r --name-only baseline-before-overhaul -- tests/`，以及 [批准清单](../phase0/APPROVED_TEST_CHANGES.json) 和 [运行器追加哈希](../../tools/run_phase0.py#L111)。源码检索同时覆盖现有定向回归和本地未提交用例。下面的行号是断言或用例起点。本轮为静态盘点。以下是源码断言和可能冲突，执行基线留待实施前。

| 状态与文件 | 相关断言和可能冲突 |
|---|---|
| 受锁 [browser_smoke.py:71](../../tests/browser_smoke.py#L71)、[84](../../tests/browser_smoke.py#L84)、[128](../../tests/browser_smoke.py#L128) | 从数据管理打开楼幢表创建后仍可切回科室。从裸 `#beds` 选择三个旧段，点击 `#bed-generate` 后直接等待 `#utility` 关闭和 3 条记录（实际保存断言第 87 行）；重入床号表后可勾 `001` 调科。C1、C2、C3。 |
| 受锁 [browser_workflow.py:448](../../tests/browser_workflow.py#L448)、[859](../../tests/browser_workflow.py#L859)、[918](../../tests/browser_workflow.py#L918)、[955](../../tests/browser_workflow.py#L955)、[1570](../../tests/browser_workflow.py#L1570)、[1837](../../tests/browser_workflow.py#L1837) | 448、1512、1837 要求子科室实际归属、`#filter` 值、`#list-table` 行及返回原科室。859–896 依赖楼幢表单值为名称、楼层重置、390 无整页／编辑器横向溢出、机动预览和汇总；918–929 要求 `#bed-summary` 文案、2 行、刷新和旧床号切换；955–961 要求再点床号解除范围；1578–1583 从裸路由直接勾选、原生确认调科，1590–1603 延伸至历史和导出。C1、C3–C6。 |
| 同一受锁 [browser_workflow.py:177](../../tests/browser_workflow.py#L177)、[246](../../tests/browser_workflow.py#L246)、[497](../../tests/browser_workflow.py#L497)、[814](../../tests/browser_workflow.py#L814)、[1086](../../tests/browser_workflow.py#L1086)、[1499](../../tests/browser_workflow.py#L1499) | 48、177、246、266、814、963、1048、1077、1111、1641 覆盖首页、科室模式、床位入口、统计、压力、空态及焦点。497、1142、1606 覆盖窄屏导航及截图。1086、1499 覆盖科室床位标签、返回、分组和差异文案。628–789、791、1183、1309 验证共享确认、导入、迟到响应和历史。C4–C6。 |
| 追加受锁 [browser_csp_tour.py:33](../../tests/browser_csp_tour.py#L33) | `#data/buildings` 要求 `#list-table` 且 `page==='data'`，其余床位子路由要求原台账／汇总壳；40–43 直接执行 `window.generateBeds()` 并要求 `#utility` 可操作，45–62 还依赖共用编辑与刷新入口。C3、C4。 |
| 受锁 [browser_summary_cards.py:34](../../tests/browser_summary_cards.py#L34)、[browser_dashboard_headers.py:19](../../tests/browser_dashboard_headers.py#L19)；追加受锁 [browser_phase0_formulas.py:95](../../tests/browser_phase0_formulas.py#L95) | 前五和全量、首页机动和其他归属、空列表、分母守恒、历史及标题尺寸。全量清单内旧按钮点开 `#bed-summary`。C4。 |
| 受锁 [browser_search.py:20](../../tests/browser_search.py#L20)、[search.test.js:11](../../tests/search.test.js#L11) | 浮层分组、可见标题、键盘／日期／更短视口，以及 Node 床位夹具 `id/number/ward/department/room/notes`，床号前导零和 `__mobile__` 文案（15–21、83–87）。病区、楼幢夹具保留名称与别称（13）。没有找到直接断言搜索床号点击后留在首页的专用用例。C6。 |
| 受锁 [test_buildings.py:13](../../tests/test_buildings.py#L13)、[test_department_rollup.py:56](../../tests/test_department_rollup.py#L56)、[test_workflows.py:58](../../tests/test_workflows.py#L58) | 楼层及别称、机动、同楼同号与异楼同号、Excel 与历史（13–65）；科室汇总但行保留原归属；床位转科、两种模式防重、台账重导更新同一对（58、88、95、106、113、129）。业务语义保持。 |
| 1C 定向回归 [test_1c_bed_selectors.py:33](../../tests/test_1c_bed_selectors.py#L33)、[browser_1c_medical_metrics.py:30](../../tests/browser_1c_medical_metrics.py#L30)、[browser_home_single_row_pressure.py:91](../../tests/browser_home_single_row_pressure.py#L91)、[test_phase0_formulas.py:53](../../tests/test_phase0_formulas.py#L53) | 日期边界、Excel、启停、防重、零张关联、开放／核定独立、床位入口，1／2／14／25 行布局；保留并新增五个筛选的行集对照。 |
| 1C 迁移回归 [test_1c_building_migration.py:77](../../tests/test_1c_building_migration.py#L77)、[test_1c_migrations.py:203](../../tests/test_1c_migrations.py#L203) | v5 兼容表单、Excel 往返、人工映射、歧义和未来冲突、D5、回退、同 revision 恢复使旧票据失效；只作为临时合成库验收。 |
| 其它定向 [browser_output_security.py:41](../../tests/browser_output_security.py#L41)、[browser_department_workspace.py:52](../../tests/browser_department_workspace.py#L52)、[browser_workbench_optimizations.py:47](../../tests/browser_workbench_optimizations.py#L47)、[test_workbench_aggregation.py:18](../../tests/test_workbench_aggregation.py#L18) | 字面展示与预览（41、108）、科室日期／焦点返回（20、52、109）、跨页导出和查看日失败（47、74、115）、混合计数组。后三份含本地未提交用例。纳入候选基线核对，保留文件原样。 |

**按交互契约计 3 项直接冲突、3 组兼容风险。** 直接冲突针对草案相应选项同时原样实施的情况，计数单位是契约。同一条测试可受多个契约影响。本轮已复现的新失败数无实测结论。

| 编号 | 分段 | 冻结契约与条件 |
|---|---|---|
| C1 直接 | 4c-1／4c-3 | 裸 `#beds` 改成只显示选中病区的工作区后，原直接访问完整床号台账的语义消失。工作树的预览即使碰巧有目标床号，也无法保证所有旧场景。保持裸路由台账契约可消除。 |
| C2 直接 | 4c-5 | 每批新增人工确认与 smoke 87 首次点击即保存并关闭相冲突。小批量保留一键时，现有三张冒烟仍符合旧合同。 |
| C3 直接 | 4c-2 | 将 `#data/buildings` 自动改写成 `#beds/config` 与 CSP 的 `page==='data'` 冲突。移除旧按钮也影响 smoke。旧路径可渲染同一配置组件并保留数据管理入口的返回动作。 |
| C4 兼容 | 4c-1／4c-4／4c-5 | 更换 `#bed-summary`、`#list-table`、旧分段、汇总标签、`#utility` 或将全局旧入口模块私有化，会影响 workflow、summary_cards、CSP。保留选择器、文本和可调用入口即可分别验证。 |
| C5 兼容 | 4c-2／4c-5 | 表单楼幢值从名称直接换 ID、改变 390 抽屉宽度、改科室返回焦点／范围或删除重选清范围，会影响 workflow。新路由 ID 与旧表单兼容值可以共存。 |
| C6 兼容 | 4c-5 | 搜索换索引结构、浮层行为或改掉共享详情／返回行为，会影响 Node 床位夹具和 browser_search。保留公共搜索结构并只改床号目的地。 |

## 旧稿 Spec 引用去向

| 评审稿引用 | 修订稿依据 |
|---|---|
| 根规范 L58、L220 | [Spec v2 §2.2 R1–R4](../MASTER_SPEC_v2.md#22-入口规则) 和 [§5.7 数据管理](../MASTER_SPEC_v2.md#57-数据管理) |
| 根规范 L212 | [Spec v2 §5.5 病区与床位页](../MASTER_SPEC_v2.md#55-病区与床位页) 与 §9 D1／D5 |
| 根规范 L523 | [Spec v2 附录 A4.6](../MASTER_SPEC_v2.md#a46-核心-selectors-与精确公式) |
| 根规范 L68、L106 | Spec v2 §3.1–3.2、[§3.4 详情抽屉](../MASTER_SPEC_v2.md#34-详情抽屉新增取代居中弹窗嵌套详情)、§3.7、§3.9 |
| 评审稿其余泛称 | Spec v2 §0、§3.3、§5.1–5.2、§6.4–6.5、§7–9。根规范依然是仓库的一般实施基准，本次修订按用户要求具体引用 v2。 |

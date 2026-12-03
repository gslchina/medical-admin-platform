# 日常办公五步闭环 · 第二阶段

依据 [根规范 §4](../../MASTER_SPEC.md)。在 `overhaul` 上以 `e9c99b7` 开始，数据库、附件、账号和服务测试均使用临时合成环境。

## Chromium 兼容性草案

在 `git archive e9c99b7` 导出的隔离源树内，将 `tests/browser_workflow.py:48` 的标量比较替换为同义计算值检查。原用例的布局、视口、菜单文案、键盘焦点及通讯录跳转断言依原样运行。

```diff
-        self.assertEqual(self.page.locator('.stat-label').first.evaluate('(e)=>getComputedStyle(e).justifyContent'),'flex-start')
+        self.assertIn(self.page.locator('.stat-label').first.evaluate('(e)=>getComputedStyle(e).justifyContent'), ('flex-start', 'flow-start'))
```

Chrome `158.0.8127.88` 与 Edge Chromium `141.0.3537.71` 分别 1/1 通过。日期预检均为 2026-11-26。草案 CRLF 原始字节 SHA-256 为 `8f0b55a5da6e40ba984c8c4ed56ef11d25bf6b4e375c068189f28688933ec54e`。正式工作区的原 SHA-256 与批准清单相符。 [Chrome](../../tools/.cache/phase0/office-stage2-20261126/clinic-chrome/case.log) · [Edge](../../tools/.cache/phase0/office-stage2-20261126/clinic-edge/case.log) · [草案及摘要](../../tools/.cache/phase0/office-stage2-20261126/css-compatibility-draft.json)

正式门禁同时比对工作区文件整字节 SHA-256、历史 B03 确认提交、索引以及清单历史。建议为这一次授权更新批准清单中该文件的单个 SHA-256，并在运行器中验证整次审核仅改上述断言和对应 SHA-256，继续锁定审核后的精确内容及后续历史。原 B03 的审阅和旧基点仍能按当前规则验证。需要能改 `docs/phase0/APPROVED_TEST_CHANGES.json` 单个摘要和 `tools/run_phase0.py` 这一次冻结规则的明确授权。 [批准清单](../phase0/APPROVED_TEST_CHANGES.json) · [门禁冻结校验](../../tools/run_phase0.py)

## 第二阶段范围与冻结断言

| 需要兑现的界面规则 | 对应现有断言 | 验收调整 |
|---|---|---|
| 一屏展示所有办公类型。保留筛选、备注、收件、电话、状态动作 | `tests/browser_office.py:35,40` 要求默认只显示督办两条、办结后只剩一条 | 核对统一台账的明细 ID、在办／全部／已办结切换及办结前后结果 |
| 唯一「+ 新建工作事项」，方式 B 勾选多科室，撤除旧文稿库入口 | `tests/browser_office.py:37–39` 强制点击旧「新建专项」、提交单科室和点击旧资料库模板 | 用 A、B、A+B 的统一新建路径替代旧入口验证。旧文稿和单科室历史记录仍验收可读 |
| 工作台账、完整日程历、工作汇总与简报三个标签 | `tests/browser_office.py:44–48` 强制遍历旧 `home/collections/calendar` 标签 | 验证三个新标签和响应布局，可保留既有深链接兼容 |
| 统一 KPI 范围、顺序及相应明细 | `tests/browser_phase0_formulas.py:135–139,156–188` 和 `tests/browser_1c_office_selectors.py:34–43,62–64` 使用旧顺序、督办集合、专项选择器与日期行为 | 用根规范 §4.4 的指标和名单断言替代，逐条核对 D2、D3、D5 仍适用的登记 |
| 8:4 双栏与新的卡片母版 | `medical_admin/static/office.css` 在现有 17 条路径之外 | 若要替换现有办公样式，授权该路径进入精确范围 |

第二阶段的提交顺序是新标签、导航和布局，统一新建和事项工作区，最后联动日历、合成浏览器回归及宽度检查。开启新 UI 前须批准上述确有冲突的用例及保护规则。保留附件版本、下载和审计的既有实质断言，继续使用同一事项 ID。第三阶段启用统计简报和 AI 配置时再实现相应标签内容。

## 本轮已提交的兼容实现与回归

- `819d6b0` 在现有办公视图扩展检索，覆盖标题、正文、经办人、涉及科室、推进备注和附件文件名。收件和撤销都向现有事务提交原状态及 revision。提交状态与保存状态不符时阻止反向覆盖。旧请求可继续省略状态字段。
- 在正式工作区以实际测试类为入口运行搜索、收件、旧办公、附件和办公 selector，共 12/12 通过。初次用了模块名，unittest 顺带收集其导入的首页测试，命中已知的 Chrome 字符串断言。改用明确的类名后完成本轮定向验证。新增收件后端及既有办公、附件、时间戳等定向组获 18/18。日期预检均为 2026-11-26。[12 项定向日志](../../tools/.cache/phase0/office-stage2-20261126/stage2-office-foundation-classes.log) · [首次模块调用日志](../../tools/.cache/phase0/office-stage2-20261126/stage2-office-foundation-green.log) · [18 项后端回归](../../tools/.cache/phase0/office-closed-loop-20261126/stage2-receipt-green.log)
- 同一单行草案在隔离副本运行 Chrome 158 浏览器回归，177 项通过，4 项既有预期失败，未登记失败、意外通过和跳过均为 0。CSP 全站巡检 55 步，应用违规 0。日期预检 Python 与 Chromium 均为 2026-11-26。正式工作区保护检查通过，继续使用原批准摘要。隔离回归验证了断言草案的行为，正式重新锁定所需的改动见上一节。[隔离浏览器回归](../../tools/.cache/phase0/office-stage2-20261126/css-draft-browser-regression.log) · [日期预检](../../tools/.cache/phase0/office-stage2-20261126/css-draft-browser-regression.preflight.json)

## 授权前的待决记录

1. 核准单行兼容断言后，允许批准清单更新该文件的原始字节摘要，以及让运行器严格接受这一次测试与摘要的配对改动。两项都需批准才能把草案合入正式闸门。建议保留原保护基点，锁住本次精确内容、索引和历史。
2. 统一 UI 的入口、类型集合和 KPI 口径需要授权更新上述冲突的办公浏览器用例与相应保护。涉及预期失败的情况，在替换前核对登记变化并单独确认。若用现有办公样式文件落地 8:4 与新卡片，需批准 `medical_admin/static/office.css` 的精确源码路径。

## 2026-12-03 实施记录

统一入口支持科内专人、多科室落实和组合事项。三种方式生成同一个台账事项 ID。依据附件按文件单独验证并归档，分别保存收到日期、版本备注和同名版本。部分附件被拒绝时，已归档文件立即显示在台账。失败文件保留待处理的选择和元数据。

主屏使用 8:4 双栏。四张指标卡从同一次 `/api/office/work-items` 快照取得数字与对应事项 ID。台账支持状态、经办人、涉及科室、备注和附件文件名筛查。行内提供推进备注、收件、撤销、电话、附件预览和办结。收件撤销绑定原操作返回的 revision 与实际时间戳。历史记录仍可编辑状态、优先级和原有数据指标。配合部门文字未编辑时保留原关联。

联动日历默认展示含今天的 7 天，支持点日期过滤、返回近期和按月回溯。办公页显示本机今日日期。退出办公页后继续使用先前选定的医疗查看日。事项编辑使用右侧抽屉，内容独立滚动。

### 重新加锁的文件和依据

| 文件 | 差异与验收依据 |
|---|---|
| `tests/browser_workflow.py` 第 48 行 | 首页 `justify-content` 接受 Chromium 的 `flex-start` 与 `flow-start` 两种等效计算值。原布局、键盘与导航断言继续执行。 |
| `docs/phase0/APPROVED_TEST_CHANGES.json` | 仅替换上述浏览器文件的单个原始字节 SHA-256。 |
| `tests/browser_office.py` | 将旧独立模块入口与列表替换为三标签、唯一新建、A/B/A+B、日期联动和行内操作断言。覆盖部分上传、历史指标编辑、医疗日期隔离、附件草稿和并发撤销。 |
| `tests/browser_1c_office_selectors.py` | 改从统一台账的后端快照核对四卡和精确事项 ID。覆盖跨周、跨月、跨年和办结状态。 |
| `tests/browser_phase0_formulas.py` | 将旧办公定位器改为统一台账的指标卡和事项行。D3 点击名单及 D5 历史收件改为普通回归断言。 |
| `tests/phase0_known_differences.json` | 撤出已修复的 DIFF-D3 和 DIFF-D5 预期失败登记。保留 DIFF-D2 与 DIFF-D6 的登记和断言。 |
| `tests/browser_1b_idle_session.py` 与 `tests/browser_csp_tour.py` | 锁定用例补填统一新建的必填经办人。CSP 巡检使用新的 A/B/A+B 用例。 |
| `tools/run_phase0.py` | 继续验证 B03 三个历史节点。核验获准变更的测试历史、提交与索引字节、工作区原始字节和 SHA-256。后续源码允许路径加入 `medical_admin/static/office.css`。 |
| `tools/capture_phase0.py` | 催收截图通过统一台账的「科室落实中」进入。基线目录继续用于原 40 张截图的摘要校验。 |

### 定向证据

- 并发撤销复现中，修改前撤销返回 200 并反向改动另一笔收件。修改后返回 409，原收件状态和 revision 通过核对。三项定向收件用例通过。 [复现](../../tools/.cache/phase0/office-stage2-20261126/stage2-resume-20261203-receipt-red.log) · [修复验证](../../tools/.cache/phase0/office-stage2-20261126/stage2-resume-20261203-receipt-green.log)
- Chrome 158 和 Edge 141 均通过原首页兼容用例。12 项定向办公与兼容用例通过。 [Chrome 定向日志](../../tools/.cache/phase0/office-stage2-20261126/stage2-resume-20261203-registry-focused.log) · [Edge 结构化结果](../../tools/.cache/phase0/office-stage2-20261126/stage2-resume-20261203-edge.json)
- 已复现部分上传、历史编辑、附件草稿和日期边界问题。修正后的 12 项办公、附件及锁定定向用例通过。 [附件和编辑复现](../../tools/.cache/phase0/office-stage2-20261126/stage2-resume-20261203-review-red.log) · [草稿和日期复现](../../tools/.cache/phase0/office-stage2-20261126/stage2-resume-20261203-draft-date-red.log) · [修复验证](../../tools/.cache/phase0/office-stage2-20261126/stage2-resume-20261203-review-green.log)

### 视觉核验

固定 2026-11-16 的合成办公快照，覆盖 1920、1440、1280、1024 及 200% 等效视口。七个场景共 35 张截图，记录 5,175 次控件几何测量。最终页内溢出、附件字段越界、页面错误和应用 CSP 违规均为 0。1024 宽度人工复核发现的附件字段重叠已在 `96930f4` 修正。 [视觉结果](../../tools/.cache/phase0/office-stage2-20261126/stage2-visual/office-resume-20261203-final/completed.json) · [工作台账](../../tools/.cache/phase0/office-stage2-20261126/stage2-visual/office-resume-20261203-final/01-home-1440.png) · [新建与附件](../../tools/.cache/phase0/office-stage2-20261126/stage2-visual/office-resume-20261203-final/06-form-files-1024.png)

因修正抽屉附件布局而中止的首次全量已保留。该轮后端 226 项通过，浏览器未全部结束。最终源码从头运行默认闸门。 [首次全量日志](../../tools/.cache/phase0/office-stage2-20261203-full/full.log)

### 全量门禁

在 `96930f4` 以临时合成库运行 `.venv/Scripts/python.exe -X utf8 -B tools/run_phase0.py --suite all`，退出 0。

| 检查 | 实测结果 |
|---|---|
| 后端 | 226 项全部通过 |
| 浏览器 | 189 项执行，187 项通过，2 项登记预期失败 |
| 分类 | 未登记失败、意外通过、跳过、缺失登记均为 0 |
| Node 与冒烟 | Node 15 项通过，冒烟用例退出 0 |
| 全站 CSP 与默认截图 | 55 步巡检应用违规为 0。默认 40 张截图均已归档，页面错误为 0。 |
| 冻结和源码范围 | 原 B03 与后续批准测试的字节和历史通过校验。精确允许 18 条源码路径，Git 跟踪的私有数据路径为 0。 |

当前登记的预期失败为 DIFF-D2 催收逾期独立指标和 DIFF-D6 职称分类点击名单。办公日历与统计依根规范 §4.1–4.4 验收。期间汇总和 AI 简报进入第三阶段。 [全量日志](../../tools/.cache/phase0/office-stage2-20261203-final-gate/full.log) · [结构化结果](../../tools/.cache/phase0/office-stage2-20261203-final-gate/RESULTS-all.json) · [默认截图清单](../../tools/.cache/phase0/office-stage2-20261203-final-gate/screenshots/manifest.json)

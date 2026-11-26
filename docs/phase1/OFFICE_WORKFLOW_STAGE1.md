# 日常办公五步闭环 · 第一阶段

对应 [根规范 §4](../../MASTER_SPEC.md)。第一阶段交付数据基础、兼容迁移和期间统计。实现路径使用既有源码允许范围。

1. 保留原办公事务、事项 ID、六类原始有效载荷和附件 BLOB。沿用现有迁移事务框架，新建独立办公工作事项版本和立项时间表。预览、确认、备份与恢复覆盖临时合成库及旧版本。
2. 服务端在工作事项版本启用后的首次创建时记录立项时间，旧记录及旧站导入继续保留未知立项日。办结、行动备注、科室收件和附件维护仍指向同一事项。
3. 期间统计按根规范 §4.4 计算。同一读取事务提供指标、ID 和明细。办公已登记差异和原界面回归沿用既有判据。第二、三阶段的交付门槛见根规范 §4.6。

## 基线

在 `732159b` 的原办公、HTTP、迁移、恢复及公式用例上实跑，78 项通过。日期预检 Python 与 Chromium 均为 2026-11-26，本地 08:07:15 +08:00。[基线日志](../../tools/.cache/phase0/office-closed-loop-20261126/existing-baseline.log) · [日期预检](../../tools/.cache/phase0/office-closed-loop-20261126/existing-baseline.preflight.json)

## 实现与验证

- 规范提交 `10b2b22`。根规范 §4 纳入五步闭环及三阶段。旧 v2 保留作既有阶段证据，`AGENTS.md` 指向根规范。
- 数据层提交 `a1adb18`。迁移使用 `office_workflow_schema_version=1` 和独立 `office_work_item_dates`，旧 `office_schema_version` 的接口行为继续适用。`POST /api/office/work-items/migrate` 接收现有 revision，可选 `preview: true`，确认时复用完整备份、事务、备份后复核及迁移日志。预览只读。重复执行保持幂等。
- `GET /api/office/work-items/summary?start=YYYY-MM-DD&end=YYYY-MM-DD` 提供含首尾的本地日期统计，可传 `owner`，空值筛选未指定经办人的记录。返回同一事务的指标、名单 ID、期间明细和 revision。组合事项使用原 ID 和同一份经办人及科室资料。已收统计匹配唯一应报名单及期末前有效登记，忽略名单外旧键。
- 新建事项首次保存记录服务端立项时间。旧库和旧 JSON 缺少可核实的立项日，迁移时保留原值，按未知呈现。早于本期但在本期办结的历史事项仍能进入办结统计。修改、备注和恢复保留可信立项时间，删除同事务清除对应时间。按期率使用当前截止／安排日，催收响应率基于当前保存的登记。在现有数据模型下，重开前办结及撤销前收件缺少时点快照。
- 使用现有受保护的临时运行环境执行定向测试。新增迁移、统计和 HTTP 共 14/14，覆盖 9 条合成在办事项、事项 ID 和完整原载荷、备注及时间、两版附件的元数据、原始 BLOB 和 SHA-256，以及坏 revision、版本不匹配、磁盘满、失败回滚和备份恢复。原迁移、办公及 HTTP 定向回归共 56/56。首次测试留档作为功能从缺失到可用的证据。[新增最终日志](../../tools/.cache/phase0/office-closed-loop-20261126/office-stage1-final-targeted.log) · [既有相关回归](../../tools/.cache/phase0/office-closed-loop-20261126/workflow-migration-green.log) · [首次 HTTP RED](../../tools/.cache/phase0/office-closed-loop-20261126/office-workflow-http-red.log) · [首次迁移 RED](../../tools/.cache/phase0/office-closed-loop-20261126/workflow-migration-red.log) · [首次统计 RED](../../tools/.cache/phase0/office-closed-loop-20261126/office-metrics-red.log)
- 用 `git archive 732159b` 导出的旧代码分别读取迁移前及迁移后的合成副本，9 条事项、备注、收件时间和两份附件一致。以迁移前校验过的完整 SQLite 快照原生还原到新文件，原始事项载荷和附件逐字节一致，完整性检查为 `ok`。旧代码的应用级恢复支持迁移前备份，但会规范化 JSON。带新迁移标记的备份应由新代码应用级恢复，旧代码明确拒绝且目标库保持原状。若上线后需要回退，先保全回退前最新备份以保留其后写入，再按批准的方案选用已验证的迁移前快照。[旧版读取与原生回退证据](../../tools/.cache/phase0/office-closed-loop-20261126/legacy-732159b-compatibility.json)

## 全量闸门中止

在 `a1adb18` 首次运行 `.venv/Scripts/python.exe -X utf8 -B tools/run_phase0.py`。预检 Python 和 Chromium 同为 2026-11-26（UTC 00:16:11.167742，本地 08:16:11.167742 +08:00）。后端 214/214 通过，全站 CSP 巡检 55 步、应用违规 0。

浏览器阶段首个观察到的失败为 `browser_workflow.WorkflowBrowser.test_cockpit_visual_match_layout_and_navigation`。按停止条件于本地 08:31:08 中止该次进程，运行器原退出码 -1，外层归档脚本退出 1。浏览器运行器尚未输出累计异常栈，因此具体断言、原因与全量结果仍待确认。首个日志单独保留，复跑次数为 0。当前已知差异登记维持 4 项，闸门未形成最终分类或本轮 40 张截图。[首个失败原日志](../../tools/.cache/phase0/office-closed-loop-20261126/gate-first/first-failure-observed-browserall.log) · [全量日志](../../tools/.cache/phase0/office-closed-loop-20261126/gate-first/full.log) · [中止记录](../../tools/.cache/phase0/office-closed-loop-20261126/gate-first/STOP.txt)

## 首页首败定向归因

在 `a1adb18` 和用 `git archive` 导出的 `732159b` 上分别单独运行 `browser_workflow.WorkflowBrowser.test_cockpit_visual_match_layout_and_navigation`。两次 Python／Chromium 日期均为 2026-11-26。首跑被动采样记录的 Chrome 版本为 `158.0.8127.88`，与本轮 Chrome 复现相同。两版都在 `tests/browser_workflow.py:48` 失败，期望 `flex-start`，实际 `flow-start`。断言发生在导航交互之前。首跑的堆栈仍缺失，诊断获得的是同环境的复现堆栈。[当前版堆栈](../../tools/.cache/phase0/office-closed-loop-20261126/cockpit-first-failure/candidate-direct/exception.txt) · [失败截图](../../tools/.cache/phase0/office-closed-loop-20261126/cockpit-first-failure/candidate-direct/failure.png) · [旧版堆栈](../../tools/.cache/phase0/office-closed-loop-20261126/cockpit-first-failure/legacy-direct/exception.txt)

根因是 Chrome 158 对该 flex 属性的计算值序列化与旧断言不同。首页 CSS 仍声明 `justify-content:flex-start`。在同一 Chrome 158 上，独立探针对 `flex-start` 和 `flow-start` 均得到子元素位置 `[0,20]` px，`center` 对照为 `[52,72]` px。当前与旧版的首页失败截图逐文件 SHA-256 一致，主页的七项导航及 `#F4F7FB` 背景在失败现场均可见。两提交的静态资源、受锁用例、批准清单和运行器经 Git 对照一致。[浏览器现场](../../tools/.cache/phase0/office-closed-loop-20261126/cockpit-first-failure/candidate-direct/observation.json) · [计算样式和布局探针](../../tools/.cache/phase0/office-closed-loop-20261126/cockpit-first-failure/candidate-visual/manifest.json)

用本机已安装的 Edge Chromium `141.0.3537.71`，在 `a1adb18` 上直接运行原用例，1/1 通过。用例覆盖原有五档响应截图、七项导航、焦点回退和通讯录跳转。本轮没有运行其他浏览器用例或全量闸门。[原用例通过日志](../../tools/.cache/phase0/office-closed-loop-20261126/cockpit-first-failure/candidate-edge/case.log) · [五档用例截图](../../tools/.cache/phase0/office-closed-loop-20261126/cockpit-first-failure/candidate-edge/)

以相同 Chrome 158、相同合成数据及固定日期对照首页与普通登录，1920／1440／1280／1024 共 8 张图完成像素核对。首次其中 7 张零差异。1024 登录页首次有 424 像素差异，范围限于 52×52 的盾牌图标。独立重采两份代码并各拍两次，4 张 1024 图逐文件 SHA-256 相同，图标位置、渐变、阴影及 SVG 几何值相同。跨浏览器版本的历史图对照和首次局部差异均留档。[最终视觉核对](../../tools/.cache/phase0/office-closed-loop-20261126/cockpit-first-failure/visual-verification.json) · [首次像素差异](../../tools/.cache/phase0/office-closed-loop-20261126/cockpit-first-failure/home-login-pixel-delta.json)

现有授权下，定向运行使用明确指定的已验证浏览器。若要求 Chrome 158 的原闸门通过，最小的判据变更是将第 48 行改为核验标签内容是否起始对齐，并保留其余布局及导航断言。该文件受整文件哈希和历史保护约束，变更须同时审阅相应的保护规则。Chrome 158 的原断言和第一阶段全量放行仍待处理，已登记差异清单保持原记录。

## 待确认

- 第一阶段请审阅上述统计口径与迁移证据。合成库通过验证，正式库中的 9 条事项、备注和附件需在独立授权的上线步骤由用户核对。
- 第二阶段将废止旧新建及资料库入口。受锁的 `tests/browser_office.py` 仍通过原催收入口、资料库文稿模板和原标签触发用例。进入第二阶段后应列出逐项替代判据，先取得针对受锁用例的路径级授权。若实施确需修改当前允许清单外的 `medical_admin/static/office.css`，同样按路径授权处理。

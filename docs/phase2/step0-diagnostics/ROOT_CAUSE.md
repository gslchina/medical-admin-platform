# 步骤 0 根因诊断（只读）

## 结论
**B：有新版本，但 effective 与 self.now 不一致；失败 6/6 次。**
首次失败后额外运行 5 次，均独立进程、临时数据目录和浏览器。没有修复。

证据不支持真实产品的“背景点击提前关闭编辑器／丢失保存”缺陷。保存成功，断言读取前一天快照。临时运行器日期环境未对齐：仅设置 TZ，没有使用正式运行器的 offset_clock。不是已证实的中止影响，也不能称随机抖动。未做时钟对齐后的对照，不宣称正式运行器已通过。

## 首次失败记录
完整读取 single-01.txt。其无事件时间戳，精确首次断言时刻不可恢复。
文件落盘时间（作为首次失败记录时间）：
- 用户本地 Asia/Shanghai：2026-11-18T07:56:26.277987+08:00
- UTC：2026-11-17T23:56:26.277987+00:00

tests/browser_workflow.py:745：实际“新号码”，预期“保存中不可退出”。
本轮首次异常捕获：UTC 2026-11-17T23:59:29.321732+00:00，即用户本地 2026-11-18T07:59:29.321732+08:00。原日志 FAILURE_TIME.local 为 Python 进程感知的 +00:00，不应误称用户本地时间。

## 代码路径与同步性
- app.js:366：today() 取浏览器本地年月日。
- app.js:730–736：默认 effective=preset._effective||today()，写入 editorContext。
- app.js:668–669：保存 payload 使用 c.effective。
- app.js:660–664：确认保存按钮提交 edit-form。
- app.js:747–750：submit 同步 preventDefault、检查 loading/busy，读取表单；第 750 行同步设置 c.busy=true、按钮 disabled 和 #edit-form aria-busy=true，均在任何 await 之前。没有独立 saving 标志，只有“正在保存…”按钮文字。
- app.js:756–764：核对分支 await preview；实际保存前同步禁用确认框按钮。
- app.js:765：await api('/api/save',payload) 成功后才关闭 #edit-confirm 和 #editor，再 refresh。
- app.js:766：异常显示错误，finally 清除 busy 与表单 aria-busy。两个 dialog 自身不设置 aria-busy。
- app.js:387–395：requestDialogDismiss 第 389 行检测 editor/edit-confirm 且 busy，直接返回。
- app.js:838–850：背景点击须 pointerdown/pointerup 同处当前顶层 dialog 外，再调用 requestDialogDismiss。
- tests/browser_workflow.py:523、:558–559：self.now 来自 Python date.today()，record() 默认读 self.now 快照。
- medical_admin/server.py:17、:167：默认日期来自 date.today()。
- medical_admin/db.py:364–369：history 按 effective DESC、seq DESC。
- tools/run_phase0.py:159、:172–174、:211–213：正式运行器设置 TZ、浏览器时区，并用 offset_clock 包裹测试。
- tests/phase0_support.py:14–31：offset_clock 对已导入业务及测试模块提供显式 +08 日期。
- tools/.cache/phase0/run_contacts.py：仅设置 TZ，没有 offset_clock。本轮保留此环境，不修正后混入样本。

**窗口判断：** submit 到 busy 设置间无异步让出点，后续背景事件不能插入。所有采样背景 pointerdown 均 busy=true、formBusy=true；放行请求前的“确认框仍可见”断言通过，200 响应后才出现 close。无提前关闭证据。

## 重复性
| 次数 | 结果 | 进程秒 | 异常捕获 UTC | self.now | 服务端日 | 浏览器日 | 新版本 effective | 状态 |
|---|---|---:|---|---|---|---|---|---|
| 1 | FAIL | 6.469 | 2026-11-17T23:59:29.321732+00:00 | 2026-11-17 | 2026-11-17 | 2026-11-18 | 2026-11-18 | 200 |
| 2 | FAIL | 6.688 | 2026-11-17T23:59:36.005851+00:00 | 2026-11-17 | 2026-11-17 | 2026-11-18 | 2026-11-18 | 200 |
| 3 | FAIL | 6.859 | 2026-11-17T23:59:42.881253+00:00 | 2026-11-17 | 2026-11-17 | 2026-11-18 | 2026-11-18 | 200 |
| 4 | FAIL | 6.719 | 2026-11-17T23:59:49.598609+00:00 | 2026-11-17 | 2026-11-17 | 2026-11-18 | 2026-11-18 | 200 |
| 5 | FAIL | 6.875 | 2026-11-17T23:59:56.446543+00:00 | 2026-11-17 | 2026-11-17 | 2026-11-18 | 2026-11-18 | 200 |
| 6 | FAIL | 6.719 | 2026-11-18T00:00:03.180925+00:00 | 2026-11-17 | 2026-11-18 | 2026-11-18 | 2026-11-18 | 200 |
每次 pending 长度 1；新版本 phone=保存中不可退出，前一版本 phone=新号码。失败时两 dialog 已关闭，表单 aria-busy 已移除，busy=false。

首轮 UTC 时序：背景点击 23:59:29.265（busy=true）；保存响应被观测于 23:59:29.294835（200）；两次 close 为 23:59:29.298；失败捕获 23:59:29.321732。Python/服务端日 11-17，浏览器日和 effective 为 11-18。

逐次最后两条完整历史（按 seq）、请求 payload、响应状态及前 200 字节、日期、弹窗可见性和完整回溯见 diagnostic-01.txt 至 diagnostic-06.txt；汇总 diagnostic-results.json。

## 范围
临时脚本 tools/.cache/phase0/diagnose_backdrop.py，只在内存包装原测试并添加观察监听；失败后读取合成历史、原测试栈中的 pending 和响应。不改变断言、请求或路由放行逻辑。脚本不进版本库。
未修改应用、测试、受锁文件，未切分支/reset，未修复、未提交、未跑全量。停止等待决定。后续可对齐临时运行器与正式运行器时钟再验证，但本轮没有实施。

第 6 次跨过 UTC 午夜：self.now 在 setUp 固定为 11-17，失败时服务端当前日已为 11-18；新版本 effective 与 self.now 仍不一致，仍属 B。未隐去该变化。


## 三组 TZ 对照（2026-11-18，第二轮只读验证）

用户第 7 条已补全：正式 run_phase0.py 不得修改；若发现同类问题只报告。本轮未改它，也未改应用、测试、受锁文件、批准清单或 check_phase0.py。

### 方法
临时脚本 tools/.cache/phase0/compare_backdrop_timezone.py，不进版本库。三组各 5 次，15 个独立进程，每次新临时目录，保留 install_guard。逐组在子进程启动环境及脚本内设置对应 TZ（unset 组删除 TZ），不调用 offset_clock，不修改系统时区。原 WorkflowBrowser.setUp 按既有 browser.new_context(viewport=...) 创建 context，未添加 timezone_id。仅在内存包装测试记录运行前后数据，不改原用例文件和断言。
tzutil /g 在各进程均返回 China Standard Time。每个日志同时记录 date.today、datetime.now、datetime.utcnow、time.timezone、time.tzname、TZ、UTC、Python 感知本地时间、明确 +08 用户本地时间及实际 context 的 Chromium 日期与时区。

### 结果与判定
**三组均 5/5 通过，合计失败 0/15。** self.now 与 effective 全为 2026-11-18。不能填写“组 1 仍失败、组 2/3 通过”的条件结论；应按日期窗口分支处理，也不能因这 15 次通过否认上一轮 6/6 失败。

本机实测 TZ=Asia/Shanghai 没有给 Python 提供预期的 +08 本地时间：datetime.now 与 utcnow 相同、time.timezone=0、processLocal 为 +00:00；Chromium 仍是 Asia/Shanghai、+08。删除 TZ 或改为 CST-8 时，Python now 比 utcnow 早进 8 小时，time.timezone=-28800、processLocal 为 +08，与 Chromium 对齐。三组 time.tzname 都为“中国标准时间／中国夏令时”，因此不能仅凭 tzname 字符串判断实际偏移正确。

本轮在用户本地 08:04–08:06（UTC 00:04–00:06）运行，UTC 和上海同为 11-18，因此组 1 虽然小时错误，日期断言仍通过。上一轮在本地 07:59（UTC 前一天 23:59）建立 self.now，日期不同，故断言读旧快照；最后一次跨 UTC 午夜，但 self.now 在 setUp 已固定为前一天，仍失败。属于确定的日期窗口依赖，不能表述为无规律偶发。
按观察到的 UTC/+08 偏移，预计上海 00:00–07:59 日期不同、08:00 后相同；未另行模拟完整全天边界，不声称全天均已验证。

该证据指向本机 Windows Python 运行环境对 TZ=Asia/Shanghai 的处理不符合预期，而不是产品保存丢失。没有修改或修复该设置。

### Python 与 Chromium 并列（各组首轮）
| TZ | Python now | Python utcnow | time.timezone 秒 | Chromium Date.toString | Chromium zone |
|---|---|---|---:|---|---|
| Asia/Shanghai | 2026-11-18 00:04:53.428789 | 2026-11-18 00:04:53.428789 | 0 | Wed Nov 18 2026 08:04:53 GMT+0800 (中国标准时间) | Asia/Shanghai |
| unset | 2026-11-18 08:05:27.364325 | 2026-11-18 00:05:27.364325 | -28800 | Wed Nov 18 2026 08:05:27 GMT+0800 (中国标准时间) | Asia/Shanghai |
| CST-8 | 2026-11-18 08:06:01.474562 | 2026-11-18 00:06:01.474562 | -28800 | Wed Nov 18 2026 08:06:01 GMT+0800 (中国标准时间) | Asia/Shanghai |

### 逐次结果
| TZ | 次数 | self.now | effective | 结果 | 进程秒 |
|---|---:|---|---|---|---:|
| Asia/Shanghai | 1 | 2026-11-18 | 2026-11-18 | PASS | 6.562 |
| Asia/Shanghai | 2 | 2026-11-18 | 2026-11-18 | PASS | 6.86 |
| Asia/Shanghai | 3 | 2026-11-18 | 2026-11-18 | PASS | 6.734 |
| Asia/Shanghai | 4 | 2026-11-18 | 2026-11-18 | PASS | 6.86 |
| Asia/Shanghai | 5 | 2026-11-18 | 2026-11-18 | PASS | 6.984 |
| unset | 1 | 2026-11-18 | 2026-11-18 | PASS | 6.516 |
| unset | 2 | 2026-11-18 | 2026-11-18 | PASS | 6.859 |
| unset | 3 | 2026-11-18 | 2026-11-18 | PASS | 6.641 |
| unset | 4 | 2026-11-18 | 2026-11-18 | PASS | 6.812 |
| unset | 5 | 2026-11-18 | 2026-11-18 | PASS | 6.859 |
| CST-8 | 1 | 2026-11-18 | 2026-11-18 | PASS | 7.016 |
| CST-8 | 2 | 2026-11-18 | 2026-11-18 | PASS | 6.719 |
| CST-8 | 3 | 2026-11-18 | 2026-11-18 | PASS | 6.734 |
| CST-8 | 4 | 2026-11-18 | 2026-11-18 | PASS | 7.047 |
| CST-8 | 5 | 2026-11-18 | 2026-11-18 | PASS | 6.641 |

完整输出：tz-Asia_Shanghai-01.txt 至 -05.txt、tz-unset-01.txt 至 -05.txt、tz-CST-8-01.txt 至 -05.txt。机器可读汇总 timezone-results.json。没有重写上一轮失败记录。

### 运行器内全部相关位置
| 文件:行号 | 内容／作用 |
|---|---|
| tools/run_phase0.py:21–41 | install_guard 仅拦截临时目录外敏感文件及 SQLite；没有 TZ、时区或时钟偏移逻辑 |
| :132 | 校验截图 manifest timezone=+08:00；只断言元数据 |
| :136 | 校验每张截图 timezone=+08:00、dateOffsetMinutes=-480；不设置时钟 |
| :143 | protection 结果写 timezone=+08:00；仅报告标签 |
| :159 | **正式闸门确实设置 os.environ['TZ']='Asia/Shanghai'** |
| :171 | 调用 install_guard |
| :172–176、:182 | 包装 Browser.new_context，强制 timezone_id=Asia/Shanghai 并挂接 CSP；:182 启用该 patch |
| :188、:194 | smoke 分支导入并进入 offset_clock |
| :190–195 | smoke 子进程命令改走 tools/phase0_server.py；在 offset_clock 内运行 smoke |
| :211–213 | 各测试套件运行前进入 offset_clock |
| :223–224 | 诊断重跑在 offset_clock 内执行 |
| :227–229 | Node 与 smoke 子进程继承当前环境（未传 env）；smoke 重新调用此运行器 |
| :235–236 | 调用 capture_phase0.capture；本文件此处未再包 offset_clock；截图具体固定时钟属于被调工具，不等于本文件设置 |
| :242 | 汇总 timezone=+08:00；仅标签 |
| :243 | clockPolicy 说明 legacy real clock，golden/visual fixed 2026-11-16T12:00:00+08:00；仅说明文字 |
| tools/.cache/phase0/run_contacts.py:5 | 设置 TZ=Asia/Shanghai |
| :8 | 安装数据路径防护，不做时钟处理 |
| :9–10 | 原 unittest loader/runner，没有 offset_clock 或 context timezone patch |

两个文件没有 time.tzset 调用。正式运行器的 TZ 设置与临时脚本相同，但**不能认定该用例在正式闸门中也有相同失败**：正式闸门额外使用 tests/phase0_support.py:13–32 的 offset_clock，将已导入的 medical_admin.*、test_*、browser_* 模块 date/datetime 换成显式 +08 实现，并强制 Chromium context 时区；临时脚本均无此补偿。原生 time 或未被 patch 覆盖模块仍可能受 TZ 影响，但本轮未验证其实际缺陷，不能扩展断言。正式闸门本轮未运行、未修改。

### 既有测试只读计数
范围：tests/test_*.py 和 tests/browser*.py，排除未提交的 browser_contacts_v2.py；以 AST 统计直接 date.today()、datetime.now() 和 self.now 引用，fixture/helper 与 test_* 方法分开。不是继承传播后的受影响用例总数。

| 引用 | 直接包含的测试方法数 | fixture/helper 数 | 引用次数 |
|---|---:|---:|---:|
| date.today() | 3 | 1 | 8 |
| datetime.now() | 1 | 0 | 1 |
| self.now | 44 | 4 | 84 |

三类合并去重为 **46 个直接引用测试方法**、4 个 fixture/helper。self.now 次数包含赋值与读取；setUp 对其他方法的间接影响未冒称为直接引用。逐文件、函数及行号完整清单见 clock-read-inventory.json。

本轮停止于只读验证，不修复、不提交、不进入 Phase 2 实施。


## 步骤 0 结案后说明与引用明细

offset_clock 不是修改 Windows 系统时区，也不是修补 time 模块。它遍历已导入的 medical_admin.*、test_*、browser_* 模块，只将恰好等于标准库 date/datetime 的模块属性替换为子类；date.today() 返回显式 UTC+08 当前年月日，datetime.now(tz=None) 返回 +08 墙钟的无时区对象，显式 tz 参数保持指定时区；退出上下文后恢复。未命中的别名、其他模块、原生 time API 或随后导入模块不自动获得该补偿。

**正式闸门在本地 00:00–08:00 窗口的 Python/Chromium 日期一致性：未验证。** 本轮没有在该窗口实际运行正式闸门，也没有修改系统时间或进行时钟模拟。源码说明其意图，不能替代窗口内实测。新增临时工具复用 install_guard、offset_clock，并以与正式闸门相同的 Browser.new_context timezone_id=Asia/Shanghai 包装方式运行；它删除无效 TZ 设置，测试前读取被测模块实际 date.today() 与 Chromium 日期作预检。不是另写一套日期补偿实现。

下表逐项列出前述 46 个直接引用既有测试方法，并给出可定位的页面日期/快照相关语句。此静态表不将所有 self.now 引用夸大为直接与页面日期比较；“未见直接比较”项只是潜在日期依赖。fixtures 中 WorkflowBrowser.setUp 的 self.now、record() 默认快照及 effective/asof 辅助方法使调用它们的用例也可能间接受影响，不能只看单行比较。

| 既有测试与位置 | 引用 | 页面日期/快照相关源码证据 |
|---|---|---|
| tests/browser_csp_tour.py:25 test_whole_application | datetime.now(), self.now | 未见直接页面日期比较；日期用于造数/快照/操作，不能据此计为直接比较 |
| tests/browser_csp_tour.py:30 test_routes_crud_previews_and_restore | self.now | 未见直接页面日期比较；日期用于造数/快照/操作，不能据此计为直接比较 |
| tests/browser_dashboard_headers.py:46 test_responsive_header_geometry_and_synthetic_screenshots | self.now | 未见直接页面日期比较；日期用于造数/快照/操作，不能据此计为直接比较 |
| tests/browser_office.py:25 test_receipt_undo_phone_timeline_and_calendar | self.now | 未见直接页面日期比较；日期用于造数/快照/操作，不能据此计为直接比较 |
| tests/browser_summary_cards.py:66 test_empty_values_are_zero_and_do_not_scroll_cards | self.now | 67: self.save('people',dict(self.record(),status='离职'),self.now,self.person) |
| tests/browser_summary_cards.py:86 test_five_width_screenshots_and_footer_alignment | self.now | 未见直接页面日期比较；日期用于造数/快照/操作，不能据此计为直接比较 |
| tests/browser_workflow.py:74 test_cockpit_visual_match_long_names_extreme_and_empty | date.today() | 94: self.asof((date.today()-timedelta(days=91)).isoformat()) |
| tests/browser_workflow.py:147 test_cockpit_missing_grades_are_not_chart_categories | self.now | 148: self.save('people',dict(self.record(),grade=''),self.now,self.person) |
| tests/browser_workflow.py:249 test_off_duty_and_rotation_dialogs_share_person_row_layout | self.now | 265: expect(row).to_contain_text(self.old);expect(row).to_contain_text(self.now) |
| tests/browser_workflow.py:273 test_overview_hides_header_actions_and_shows_on_duty_rotations | self.now | 未见直接页面日期比较；日期用于造数/快照/操作，不能据此计为直接比较 |
| tests/browser_workflow.py:292 test_off_duty_dialog_refreshes_after_return_is_saved | self.now | 未见直接页面日期比较；日期用于造数/快照/操作，不能据此计为直接比较 |
| tests/browser_workflow.py:334 test_child_leader_picker_includes_parent_direct_staff_but_not_siblings | self.now | 未见直接页面日期比较；日期用于造数/快照/操作，不能据此计为直接比较 |
| tests/browser_workflow.py:353 test_leader_review_requires_confirmation_and_does_not_auto_assign_deputy | self.now | 未见直接页面日期比较；日期用于造数/快照/操作，不能据此计为直接比较 |
| tests/browser_workflow.py:377 test_person_editor_explicit_leader_checkbox_is_in_confirmation_batch | self.now | 未见直接页面日期比较；日期用于造数/快照/操作，不能据此计为直接比较 |
| tests/browser_workflow.py:387 test_leader_candidate_confirmation_and_tree_directory | self.now | 未见直接页面日期比较；日期用于造数/快照/操作，不能据此计为直接比较 |
| tests/browser_workflow.py:592 test_edit_confirmation_dialog_return_escape_and_save | self.now | 598: expect(self.page.locator('#edit-preview')).to_contain_text(self.now)；617: self.assertEqual(self.record()['phone'],'再次核对号码') |
| tests/browser_workflow.py:620 test_edit_confirmation_conflict_returns_to_form | self.now | 624: self.save('people',dict(self.record(),phone='其他窗口号码'),self.now,self.person)；630: self.assertEqual(self.record()['phone'],'其他窗口号码') |
| tests/browser_workflow.py:755 test_import_backdrop_preserves_selection_and_blocks_during_request | self.now | 未见直接页面日期比较；日期用于造数/快照/操作，不能据此计为直接比较 |
| tests/browser_workflow.py:778 test_overview_all_statistics_open_details | self.now | 784: expect(self.page.locator('#utility-content')).to_contain_text(self.now) |
| tests/browser_workflow.py:789 test_overview_study_rotation_counts_open_matching_people | self.now | 未见直接页面日期比较；日期用于造数/快照/操作，不能据此计为直接比较 |
| tests/browser_workflow.py:823 test_building_floor_select_and_mobile_allocation | self.now | 未见直接页面日期比较；日期用于造数/快照/操作，不能据此计为直接比较 |
| tests/browser_workflow.py:895 test_dashboard_current_rotations_list_people_and_export_at_view_date | date.today(), self.now | 913: self.asof((date.today()+timedelta(days=31)).isoformat()) |
| tests/browser_workflow.py:991 test_quick_contacts_use_real_enabled_records_and_follow_manual_phone_changes | self.now | 1005: self.asof(self.old)；1008: self.save('people',dict(self.record(),status='离职'),self.now,self.person)；1009: self.asof(self.now) |
| tests/browser_workflow.py:1012 test_home_workspace_history_beds_and_mobile_picker | self.now | 1020: self.asof(self.old) |
| tests/browser_workflow.py:1027 test_home_workspace_empty_history_and_directory_no_match | date.today() | 1037: self.asof((date.today()-timedelta(days=100)).isoformat()) |
| tests/browser_workflow.py:1096 test_settled_person_edit | self.now | 1098: self.assertEqual(self.record()['phone'],'今天电话')；1099: self.assertEqual(self.record()['completed_date'],self.old)；1101: self.edit();self.field('completed_date').fill(self.recent)；1104: expect(self.field('_effective')).to_have_value(self.now) |
| tests/browser_workflow.py:1138 test_historical_edit_baseline | self.now | 1139: self.asof(self.old);self.edit()；1140: expect(self.field('_effective')).to_have_value(self.now)；1144: self.assertEqual((self.record()['department'],self.record()['grade']),(self.b,'副高')) |
| tests/browser_workflow.py:1147 test_history_query_keeps_last_selected_date_when_responses_reverse | self.now | 1152: self.page.locator('#asof').fill(self.old)；1158: self.page.locator('#asof').fill(self.now)；1159: expect(self.page.locator('#footer-date')).to_contain_text(self.now)；1163: expect(self.page.locator('#asof')).to_have_value(self.now)；1164: expect(self.page.locator('#footer-date')).to_contain_text(self.now) |
| tests/browser_workflow.py:1168 test_effective_date_change_keeps_only_intended_edits | self.now | 1170: self.effective(self.old)；1174: self.effective(self.now,keep=False) |
| tests/browser_workflow.py:1197 test_editor_concurrent_update_is_not_overwritten | self.now | 1199: self.save('people',dict(self.record(),phone='其他窗口更新'),self.now,self.person)；1202: self.assertEqual(self.record()['phone'],'其他窗口更新') |
| tests/browser_workflow.py:1204 test_historical_settlement_date_keeps_current_effective_and_saves | self.now | 1206: self.field('completed_date').fill(self.recent)；1207: expect(self.field('_effective')).to_have_value(self.now)；1210: self.assertEqual(self.record(at=self.now)['completed_date'],self.recent) |
| tests/browser_workflow.py:1243 test_department_change_can_record_past_settlement_today | self.now | 1246: self.field('completed_date').fill(self.recent)；1247: expect(self.field('_effective')).to_have_value(self.now)；1251: self.assertEqual(self.record(at=self.now)['completed_date'],self.recent) |
| tests/browser_workflow.py:1254 test_past_settlement_submit_keeps_today_without_change_event | self.now | 1256: self.page.locator('#editor [name=completed_date]').evaluate('(e,v)=>e.value=v',self.recent)；1258: expect(self.field('_effective')).to_have_value(self.now)；1262: self.assertEqual(self.record(at=self.now)['completed_date'],self.recent) |
| tests/browser_workflow.py:1273 test_explicit_history_correction_shows_full_diff | self.now | 1280: self.effective(self.now) |
| tests/browser_workflow.py:1291 test_position_dropdown_optional_preserves_existing_value | self.now | 1300: self.assertEqual(self.record()['position'],'')；1305: self.assertEqual(self.record()['position'],'科员') |
| tests/browser_workflow.py:1476 test_department_empty_history_and_bed_navigation | self.now | 1487: self.asof(self.old);self.department() |
| tests/browser_workflow.py:1496 test_bulk_transfer_rebases_at_effective_date | self.now | 1497: self.asof(self.old)；1506: self.assertEqual(self.record()['department'],self.a)；1507: self.assertEqual(self.record()['grade'],'副高')；1508: self.assertEqual(self.record()['phone'],'新号码') |
| tests/browser_workflow.py:1510 test_bulk_transfer_keeps_captured_date_during_delayed_read | self.now | 1511: self.asof(self.old)；1530: self.assertEqual(self.record()['grade'],'副高')；1531: self.assertEqual(self.record()['phone'],'新号码')；1532: self.assertEqual(self.record()['department'],self.b) |
| tests/browser_workflow.py:1534 test_query_change_history_export_journey | self.now | 1561: self.asof(self.recent) |
| tests/browser_workflow.py:1605 test_functional_departments_directory_and_contact_scope | self.now | 1645: self.save('people',dict(self.record(),department=functional),self.now,self.person) |
| tests/browser_workflow.py:1652 test_public_contact_person_and_department_hierarchy | self.now | 未见直接页面日期比较；日期用于造数/快照/操作，不能据此计为直接比较 |
| tests/browser_workflow.py:1725 test_filtered_export_matches_visible_people_and_contacts | self.now | 未见直接页面日期比较；日期用于造数/快照/操作，不能据此计为直接比较 |
| tests/browser_workflow.py:1786 test_manual_maintenance_exchange_and_dated_confirmation | self.now | 1792: self.asof(self.old)；1799: self.assertEqual(self.record()['phone'],'新号码') |
| tests/browser_workflow.py:1822 test_person_change_department_uses_today_baseline_and_keeps_archive | self.now | 1823: self.asof(self.old)；1827: expect(self.field('_effective')).to_have_value(self.now)；1833: self.assertEqual(self.record()['department'],self.b)；1836: row=self.record() |
| tests/browser_workflow.py:1857 test_person_change_retirement_keeps_history_and_no_preset | self.now | 1863: self.assertEqual(self.record()['status'],'退休')；1864: self.assertEqual(self.record()['phone'],'新号码') |
| tests/browser_workflow.py:1868 test_person_change_director_retirement_refused_without_writes | self.now | 1876: self.assertEqual(self.record()['status'],'在职') |

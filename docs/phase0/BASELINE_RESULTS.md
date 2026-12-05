# T1 本次既有测试基线

执行环境：Windows，本机 Chrome，项目 .venv；浏览器固定 Asia/Shanghai（+08:00）；既有测试保留原时间逻辑。没有安装依赖或下载。

## 实际命令

```powershell
.\.venv\Scripts\python.exe -B tools/run_phase0.py --suite existing --skip-screenshots
.\.venv\Scripts\python.exe -B tools/run_phase0.py --suite existing --part backend --skip-screenshots
```

第二条修正的只是新保护层对 SQLite file: URI 的解析，不修改业务。首轮保护层误拦导致恢复测试报错，不算业务失败；修正后后端 99 项全部通过。原断言全部保留。

| 范围 | 结果 |
|---|---|
| 后端（修正保护层后完整重跑） | 99 项，通过 99，失败 0，错误 0 |
| 浏览器 unittest | 123 项，通过 118，失败 5，错误 0 |
| Node 搜索 | 15 项，通过 15 |
| 独立 browser_smoke | 见 RESULTS-baseline.json 的本次退出码 |

## 五项既有断言失败，全部保留

1. browser_dashboard_headers.DashboardHeaders.test_responsive_header_geometry_and_synthetic_screenshots：旧断言期待汇总蓝字，当前深色字。
2. browser_summary_cards.SummaryCards.test_five_width_screenshots_and_footer_alignment：调用上述同一断言失败。
3. browser_workflow.WorkflowBrowser.test_cockpit_fixed_cards_with_25_departments_and_filter：旧断言高度不超过320，当前样本493。
4. browser_workflow.WorkflowBrowser.test_cockpit_visual_match_layout_and_navigation：旧断言6导航，当前7导航。
5. browser_workflow.WorkflowBrowser.test_top_navigation_and_account_menu_work_on_desktop_and_mobile：同样期待6导航，当前7导航。

以上是现状偏离旧断言，不擅自认定业务必须改回。登记于 DISCREPANCIES B01–B05，后续评审决定旧测试更新或产品修正。旧断言未改、未 skip、未打 expectedFailure。原始执行失败明细保存在 JSON；日志为本地忽略产物。

## 范围证明

既有 tests 文件 diff 为零；没有改断言、端口、输出目录或业务源码。测试入口仅改变用例收集与截图调用的目标路径。旧截图调用的字节写到临时根；没有覆盖此前评审截图。CPython audit hook 保护临时根之外的业务路径。

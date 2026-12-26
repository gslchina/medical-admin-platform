# 开发维护与保护复验

2026-12-24 · macOS · main · HEAD `1b812ea2828b586698cc203ce112ca33b02d583e` 加未提交工作区。用户先批准开发维护，再明确批准[七处保护差异及普通测试](保护范围调整提案.md)。只改协作指引、维护文档、预检、获准的运行器差异和普通测试。

**结论**　七个质控路径已通过当前源码保护。后端及独立补验通过。调整保护前的全量验收退出 1，浏览器有四项未登记失败，仍须保留。此次没有更改业务或浏览器文件，没有把定向结果折算成全量通过。

## 运行条件

- 仅用项目外合成库、回环随机端口和本地同源 Git 副本。原工作区起始即有未提交改动。全量前逐字节核对 285 个公开源码、脚本、测试、基线和合成说明输入。调整后复验副本 286 个，变动仅为 `AGENTS.md`、`tools/dev_check.py`、`tools/run_phase0.py`、`tests/test_dev_check.py` 与新增的 `tests/test_quality_scope.py`。阶段文档在原工作区另核。
- 下文 `python` 代表已有 Python 3.12.12 验收环境。使用 Playwright 1.66.1、现有 Chrome、Node 22.22.2。进程内设置 `PYTHONDONTWRITEBYTECODE=1`、项目根目录与 `tests/`、`tools/` 及已有验收库所在的 `PYTHONPATH`。全量用独立的实际临时路径、`CHROMIUM_PATH`、`DEPARTMENT_SCREENSHOTS=optional-departments`，按[Mac 验收指引](../Mac运行与打包.md#单独运行全量验收)在进程内传入仓库原有 `core.autocrlf=true`。
- 环境首查中，隔离模式导入 Playwright 出现 `ModuleNotFoundError`，一处过时的临时目录虽有包信息却无法导入 `sync_playwright`，均退出 1。改用现有可导入的验收环境。日常 `.venv` 的 Python 3.13.12 可跑预检，未设置验收环境时会提示 Playwright 和浏览器路径。没有安装依赖。

## 首次与复验

| 执行项 | 实际结果 |
|---|---|
| 改前 `python -B -m unittest -v test_macos_build_environment test_windows_build_environment test_packaging_inputs test_qc_packaging test_phase2_scope test_1c_scope` | 16 通过，退出 0 |
| `python -B -m unittest -v test_dev_check` | 初始 5 项及扩展至 8 项均因预检入口尚未实现而失败，退出 1。实现后 8 项通过。追加场景首跑 2 失败、1 错误，缺保护路径、配置排除和外部 Git 环境隔离，修正后 11 通过 |
| 调整保护前 `python -B tools/run_phase0.py --suite all` | 退出 1。后端 414 项，413 通过、1 跳过。浏览器 328 项，324 通过、4 失败。Node 搜索 15 通过，冒烟退出 0，生成 40 张截图。原有保护检查通过，未跟踪路径当时还未计入 |
| `python -B -m unittest -v test_quality_scope` | 应用候选前在原实现复现，3 项产生 9 个失败记录，退出 1。预验与反例见[逐处记录](保护范围调整提案.md) |
| 应用后 `python -B -m unittest -v test_quality_scope test_phase2_scope test_1c_scope test_b03_protection` | 18 项通过，退出 0。真实工作区及隔离副本独立临时索引中分别核对未跟踪、已暂存两种状态，`phase1_protection()` 均通过 |
| `python -B -m unittest discover -v -s tests -p 'test_dev_check.py'` | 补两项旧分支和新增锁定测试检查时，定向首验两项失败，退出 1。修正后 13 项通过，退出 0 |
| 调整后 `python -B tools/run_phase0.py --suite all --part backend --skip-screenshots` | 419 项，418 通过、1 跳过，退出 0。两轮均仅跳过 Windows 文件大小写别名用例 |
| `node --test tests/qc_suggest.test.js`、`python -B tests/browser_qc_portal.py --channel chrome` | Node 4 项通过。独立协作端通过月度分派、三会话整改与复核、表格提交重放、汇总和专项筛选。均退出 0 |

**收集去重**　只比较收集到的用例 ID。最初副本普通发现 459 次、唯一 414 项。最终副本普通发现 464 次、唯一 419 项，项目运行器同为 419 项，集合完全一致。额外的 45 次来自重复导入的 `test_http` 34 次和 `test_web_security` 11 次。无需补跑另一轮普通发现。确认定向匹配 `test_quality_scope.` 3 条、`browser_workbench_navigation.` 19 条。

## 浏览器首败

以下为全量原始结果。运行器对四条失败各自隔离诊断一次，仍失败。没有更改测试预期、超时、差异登记或基线，没有额外重跑同一浏览器套件。

| 用例 | 证据与影响 |
|---|---|
| `browser_workflow.WorkflowBrowser.test_cockpit_visual_match_layout_and_navigation` | [旧断言](../../tests/browser_workflow.py)第 28 行要求 10 个链接，实际 11 个 |
| `browser_workflow.WorkflowBrowser.test_top_navigation_and_account_menu_work_on_desktop_and_mobile` | 同一断言，当前侧栏多出已批准的病历质控入口 |
| `browser_csp_tour.CSPTour.test_whole_application` | [巡检](../../tests/browser_csp_tour.py)首步复用上条测试，失败即停止。其余巡检场景没有完成，不能按完整巡检通过报告 |
| `browser_web_security.WebSecurityBrowser.test_real_chrome_origin_under_both_referrer_policies` | [请求序列断言](../../tests/browser_web_security.py)第 63 行期待两个登录请求，实测还记录了两次 `/api/quality`。需分开核查请求次数、时序和来源判据，现有证据无法判断是否存在安全缺陷 |

同一轮的 `browser_workbench_navigation` 19 项、`browser_quality` 11 项、`browser_inspector_role` 2 项通过。[质控测试](../../tests/browser_quality.py)会复制旧导航列表再插入质控项。后续若同步十一入口，需同时核对这处引用、分组断言、历史审批和受锁文件的原始字节。先准备差异，未获准前维持现状。

## 只读与改动边界

- `python -B tools/dev_check.py` 在原十入口匹配副本退出 0。当前工作区 `--json` 退出 1，超范围路径为 0，提示运行器已改和导航预期差异。运行器本次已获准。传入 `--plan medical_admin/quality.py --plan medical_admin/example.py` 只提示后者超范围。传入 `--plan medical_admin/../other.py` 退出 2。未创建计划文件，检查前后原 Git 索引字节与修改时间相同。
- 原运行器与获准版的保护报告仅 `allowedSourceFiles`、`changedSourceFiles` 变化，各新增相同七项。当前允许 31 项，14 条已审测试记录、40 张基线截图核对通过。运行器保留 CRLF，原始字节摘要等于[已批准候选](保护范围调整提案.md)。
- 原 `AGENTS.md` 保留原有字节，仅第 3 节增加两条。主程序和独立协作端 54 个 Python、JS、CSS、HTML 文件改前改后摘要一致。未修改 `tools/check_phase0.py`、受锁测试、`docs/phase0/`、基点、产品规范和业务代码。全量截图仅为测试产物，本轮未改页面，没有视觉改版或用户视觉确认。
- 未使用正式服务、凭据或真实资料，未做本地提交、推送、打包或 Windows 实机验收。待处理事项见[当前交接](../CURRENT_STATUS.md)。

原始全量报告 SHA-256 为 `4c29a3731425c3c91ea88accbffda16d3d5ef49d84d0e41ce127967916c42c6b`，调整后后端报告 SHA-256 为 `82c600d4a59df9b423a89e81eae8e80370713b545010591cd7ebd06442687fb6`。原始运行目录在项目外临时区，以上记录保留首败和复验结论。

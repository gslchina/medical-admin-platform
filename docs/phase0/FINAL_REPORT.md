# Phase 0 最终交付报告

基线457b298；标签baseline-before-overhaul；分支overhaul。开工时三项检查通过。仅修改tests/、tools/、docs/与.gitignore，未安装依赖、未下载、未读取或复制真实资料。

## 产出与范围

| 任务 | 产出 |
|---|---|
| T1 | INVENTORY.md、BASELINE_RESULTS.md、RESULTS-baseline.json；统一测试入口 |
| T2 | docs/DISCREPANCIES.md：A4.6共34行逐公式对照；D1–D6、B01–B05登记 |
| T3 | tools/make_fixture_db.py、tests/phase0_support.py、FIXTURES.md |
| T4 | 后端／浏览器金样本、FORMULA_COVERAGE.md、已知差异登记文件与RESULTS-golden.json |
| T5 | 10页面状态×4宽度共40张PNG、manifest、capture_phase0.py、SCREENSHOTS.md |
| T6 | .gitignore补规则、check_phase0.py、PROTECTION_CHECKS.json、SECURITY_AUDIT.md及本报告 |

T6还补齐复核发现的保护层漏检：独立空库前端比例、床位清单和占比分母测试、截图JS错误影响退出状态、Git核验失败不得假通过。没有修复业务缺陷。

## 实际执行的主要命令

```powershell
.\.venv\Scripts\python.exe -B tools/run_phase0.py --suite existing --skip-screenshots
.\.venv\Scripts\python.exe -B tools/run_phase0.py --suite existing --part backend --skip-screenshots
.\.venv\Scripts\python.exe -B tools/make_fixture_db.py
.\.venv\Scripts\python.exe -B tools/run_phase0.py --suite golden --skip-screenshots
.\.venv\Scripts\python.exe -B tools/capture_phase0.py
.\.venv\Scripts\python.exe -B tools/run_phase0.py --smoke-only
.\.venv\Scripts\python.exe -B tools/run_phase0.py
.\.venv\Scripts\python.exe -B tools/check_phase0.py
git diff --stat baseline-before-overhaul..HEAD -- medical_admin/
```

另执行了D1、空库、A13_D6的定向测试，以及复核后完整金样本重跑、Git忽略规则与失败退出128的模拟核验。测试入口的SQLite file: URI误拦已在测试工具中修正，后端重跑99项全通过；不把保护层自身错误登记为业务缺陷。

## 本次测试结果

| 实际执行范围 | 通过 | 预期失败 | 原样保留的失败 | 错误 |
|---|---:|---:|---:|---:|
| 首次既有后端（保护层校正后）99项 | 99 | 0 | 0 | 0 |
| 首次既有浏览器123项 | 118 | 0 | 5 | 0 |
| 全量复跑后端113项 | 111 | 2 | 0 | 0 |
| 全量复跑浏览器147项 | 135 | 7 | 5 | 0 |
| 复核后完整最新金样本41项 | 30 | 11 | 0 | 0 |
| Node搜索15项 | 15 | 0 | 0 | 0 |
| 独立smoke | 通过 | — | — | 0 |

全量复跑启动后，复核新增了3个浏览器保护用例，随后完整重跑最新41项金样本，因此不能把上述行简单相加。按真实执行日志的ID去重：**278项＝262通过＋11已登记预期失败＋5既有断言失败**，另有smoke通过；没有未登记失败、没有unexpected success。详细去重清单见FINAL_RESULTS.json，原始结果见RESULTS-all.json、RESULTS-golden.json。

最新入口一条命令可运行全部现有测试、最新金样本、Node、smoke、40张截图和保护核查：

```powershell
.\.venv\Scripts\python.exe -B tools/run_phase0.py
```

命令会打印通过、预期失败和登记情况；**当前应返回1**，因为5个旧断言没有改写或隐藏。只运行金样本可返回0，但日志／JSON明确列出11个expectedFailure，不能解释成业务规范全部通过。

## 差异与未解决项

- D1：停用病区仍被纳入床位，污染总数、科室数、清单与占比。本样本规范12张、当前19张。
- D2：催收已有逾期外观，缺少独立逾期指标与名单。
- D3：四办公KPI缺点击名单入口。
- D4：不可识别的旧职称值未进入待补充，G可能抬高。
- D5：旧received名单外键可能抬高R。
- D6：人员构成分类、科室进修的点击入口缺失。
- B01–B05：旧测试期待蓝色汇总、6项导航或旧固定高度；保留原断言，需后续评审决定更新，不在Phase0修。
- V01：1024通讯录表内部分操作列不在首屏，保留截图。
- E01：合成服务偶发浏览器导航断连10053诊断，测试无错误，不修server。

v2未来阶段的周期事项、统一抽屉、真正无操作锁定、安全加固和打包验收，不因Phase0完成就视为通过。A16差额是条件展示项，当前没有独立差额／空床指标；比率按基础集合核对，缺失下钻以契约预期失败登记。主样本中的D1停用病区是明确的合成旧异常，不是当前可合法录入的状态。跨系统字体与浏览器版本不承诺截图逐像素相同。

## 截图、时区和体积

1920、1440、1280、1024，每档10张；固定2026-11-16T12:00:00+08:00，Asia/Shanghai。总大小**5,094,446字节（约4.86MiB）**，提交前已报告，未超过10MiB，因此全部保留。每张manifest包含视口、路由、固定时点、时区、大小、SHA-256；40张均无全页横向溢出、无pageerror，已逐文件校验哈希。表内滚动另记录V01，不混同于全页溢出。

## 数据安全与既有测试diff

真实资料位置只按源码推导，未打开文件核实存在性。Git路径核查未发现数据库、auth.json、data/、backups/被跟踪；check-ignore --no-index已实测数据库、WAL/SHM、备份、.env.local被排除，screenshots与tools脚本未排除。

**基线已有测试文件diff为零。** 没有改任何既有断言、端口、输出目录；运行时包装器负责隔离与截图重定向。变更中对测试文件的后续调整均限本阶段新建的金样本与辅助器。

指定业务源码核验命令：

```powershell
git diff --stat baseline-before-overhaul..HEAD -- medical_admin/
```

实际输出为空：

```text
```

暂存区、工作区medical_admin/差异也为空。T1–T6分别提交，未改基线标签，不进入Phase1。建议下一步由用户审阅差异表与基线截图，再确定Phase1计划。

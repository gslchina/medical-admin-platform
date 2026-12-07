# Phase 0 现状盘点

基线：457b298；分支 overhaul；标签 baseline-before-overhaul。开工三项通过。

## 测试与执行

- tests/test_*.py：unittest 后端、HTTP、认证、版本、Excel、办公、附件。
- tests/browser*.py：Playwright 同步 API 与 unittest；browser_smoke.py 为独立可执行脚本。
- tests/search.test.js：Node 原生 node:test。
- 统一命令：`.\.venv\Scripts\python.exe -B tools/run_phase0.py`。
- 首次旧测试基线：`.\.venv\Scripts\python.exe -B tools/run_phase0.py --suite existing --skip-screenshots`。
- 不直接使用不加区分的 unittest discover：导入的测试类会被重复收集。统一入口按类的定义模块筛选并去重 ID。

## 运行前数据隔离审查

已只读审查全部 tests Python 文件的 Store／sqlite3.connect／Auth／文件访问／服务启动位置。test_* 的业务库与认证配置均来自 TemporaryDirectory；HTTP 使用端口 0、独立 Server。WorkflowBrowser.setUp（browser_workflow.py）每例创建临时库、端口 0 与合成记录；其他浏览器类借用该 fixture。browser_smoke.py 显式将临时目录传入 --data-dir。测试中的默认生产路径仅做 Path 值断言，不打开资料。Node 搜索测试仅读取静态检索代码和内联样本。

允许读取：自有源码、测试、静态图片；不读取真实资料。入口在每次执行时创建独立临时根，重设 tempfile 根并安装 CPython audit hook，阻止根外 SQLite 连接、auth.json、数据库及仓库 data/、备份内容访问；子进程 smoke 自行装同一防护。截图输出在测试入口重定向到临时目录，旧截图不覆盖。未修改任何既有测试文件或断言，故既有测试 diff 为零。

## 工具与时区

默认 Python 未安装 Playwright；项目 .venv 已有 Playwright 与 openpyxl；本机已有 Chrome，优先通过 CHROMIUM_PATH 指定，未安装依赖或联网下载。实际能否启动见本次结果。浏览器上下文固定 Asia/Shanghai（+08:00）。既有回归保留原时钟逻辑，金样本及截图使用测试侧固定时钟，不修改系统时间。

## 指标实现位置

| 指标 | 文件／函数 |
|---|---|
| 在职、返聘、类别、脱岗、科室、床位等 | medical_admin/db.py: Store.view |
| 安排进行中、到期未确认、返回当天 | Store.activity_status |
| 床位统计依据与数量 | Store.bed_summary |
| 在职集合、科室范围 | medical_admin/schema.py: is_employed, department_scope_ids, is_business_department |
| 职称、占比、轮转将结束 | static/app.js: gradeCounts, cockpitSecondaryHTML, resourcePercentage |
| 在岗卡辅助轮转与点击名单 | onDutyRotations, showOnDutyRotations, showOffDuty |
| 首页床位全清单 | bedResourceRows, bedResourceColumns |
| 办公四 KPI | static/office.js: layout |
| 督办逾期与排序 | drawTasks |
| 收件 R/N、未交逾期外观 | drawCollections |
| 本周／七天节点 | nodes, drawCalendar, dateShift |

后端提供医疗汇总，前端仍自行计算部分人数／名单／百分比；Excel 也有独立投影。办公 KPI 尚在前端，没有共享后端 KPI selector。详尽逐公式行号与一致性见 docs/DISCREPANCIES.md。

## 真实数据位置与忽略

只依据 server.default_data_dir 源码：源码运行默认仓库 data/；Windows 安装包为程序旁 data/；macOS 包为用户 Library/Application Support/MedicalAdmin。库名 medical.sqlite3，auth.json 与 backups 在同目录；附件原文在 SQLite BLOB。没有打开这些路径。

git ls-files 路径检查未发现数据库、auth.json、data/ 或 backups/ 被跟踪。现有 .gitignore 排除 /data/、*.sqlite3、auth.json、*.log；WAL/SHM、任意备份目录、.env.local 覆盖需 T6 补充并实测。静态登录图片与合成评审截图不属于真实附件。

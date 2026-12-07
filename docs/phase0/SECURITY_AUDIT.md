# T6 数据排除与变更边界核查

## 实际核验

```powershell
git check-ignore -v --no-index -- data/medical.sqlite3 medical.sqlite3 medical.sqlite3-wal medical.sqlite3-shm backups/placeholder.txt nested/backups/placeholder.txt auth.json .env.local sample.log
git check-ignore -v --no-index -- docs/phase0/screenshots/overview-1920.png docs/phase0/screenshots/manifest.json tools/run_phase0.py tools/make_fixture_db.py
.\.venv\Scripts\python.exe -B tools/check_phase0.py
git diff --stat baseline-before-overhaul..HEAD -- medical_admin/
```

第一组全部命中忽略规则；第二组全部不命中。使用`--no-index`避免“文件已经跟踪所以check-ignore不报告”造成假判断。精确规则输出及结果保存于PROTECTION_CHECKS.json。

新增规则覆盖SQLite WAL/SHM等伴随文件、sqlite/db格式、任意位置backups与attachments目录、.env.local等本地环境配置；保留.env.example。只有本地探索性结果和日志被忽略；基线、最终报告与截图可提交。

检查git ls-files的路径元数据，没有发现已跟踪的数据库、auth.json、data/或backups/内容；不打开这些路径，也不证明它们在本机是否存在。默认真实资料位置仅按server.default_data_dir源码推导，见INVENTORY。

check_phase0对Git失败采用关闭式处理：ls-files、ls-tree、diff必须退出0；check-ignore允许0/1并核对预期。不把命令失败后的空stdout当“没有差异”。已用模拟Git退出128验证会抛错。

## 固定时区与防护

测试与合成服务采用+08:00；Windows不依赖TZ变量有效性，Python使用测试侧offset_clock／fixed_clock，浏览器显式Asia/Shanghai。smoke的独立服务通过测试启动器安装同样的数据路径防护和时区。未修改业务源码、系统时间或系统时区。

数据库、auth及备份访问有CPython审计钩子；完整测试路径在运行前做源码审查；所有Server指向新建临时目录，未连接正式8765服务。无安装、无下载。

## 既有测试diff

**零。** 基线已有测试文件、断言、端口、输出目录均未改。仅新入口在运行时收集去重、设置时区、重定向截图、包装smoke服务启动。

T6复核补充修改的tests/browser_phase0_formulas.py是本阶段T4新建文件：新增独立空库前端百分比、D1清单总和与占比分母检查。runner新增截图pageErrors／blocked影响退出状态及核查入口。它们修正保护层漏检，不修复任何业务缺陷。

## 业务源码证明

指定命令输出：

```text
```

此外同时核对工作区与暂存区medical_admin/差异均为空，避免只检查已提交差异遗漏未提交改动。现有测试文件也逐路径与基线比较，输出为空。

没有清理Git历史、移动基线标签、强制推送或复制真实资料。

# 流式恢复清理修复证据

经用户确认诊断结论B后修复。原诊断40次有16次发生响应后清理竞态，既有测试未修改；完整原始证据位于 tools/.cache/phase0/restore-diagnostic/20261117T072624Z/REPORT.md。

流式恢复在文件和SQLite连接关闭后，先清理临时文件，再发送成功响应；最多5次unlink，4次0.2秒等待，总主动等待上限0.8秒。仍失败时仅警告文件名，保留已恢复数据、HTTP200和原JSON字段。JSON恢复分支保持原行为。

启动清扫仅处理数据目录直接子文件，名称精确匹配restore-*.sqlite3、lstat普通文件、非重解析点、mtime早于60秒，并显式排除当前正式数据库文件名（即使它也匹配restore-*.sqlite3）。不遍历备份目录、不读取待扫文件内容；清扫日志只含删除/失败数量。

新增 tests/test_restore_cleanup.py：20次恢复后立即无文件；前两次PermissionError后第3次删除；5次OSError后200/单条文件名警告并下次启动清扫；保护新文件、近似名、目录、正式DB（包含匹配临时命名的DB）、auth、备份、其他文件与符号链接。常规权限缺少Windows符号链接创建权限时模拟lstat；另以获准的隔离测试运行真实符号链接，已通过，不接触正式路径。

验证：初版新增4项测试通过（直接unittest discover另收集到导入的11项WebSecurity，合计15通过）；运行器筛选的真实符号链接用例1通过、退出0。既有大备份测试使用install_guard和offset_clock，10次独立进程均通过，耗时3.578–4.047秒；详见 tools/.cache/phase0/restore-fixed/20261117T080052Z/summary.json。

最终全量命令：`.venv/Scripts/python.exe -B tools/run_phase0.py`。2026-11-17 本轮运行退出0：失败0、已知差异11、意外通过0、登记缺项0。后端132（130通过、2登记预期失败）；浏览器158（149通过、B03登记失败1、登记预期失败8）；Node/smoke退出0；40截图应用CSP0。全量CSP归档：tools/.cache/phase0/csp/20261117T081922.608295Z.json（应用0、查看器0、内置文档样式3）；截图归档：tools/.cache/phase0/screenshots/csp/20261117T081919.970315Z.json（全部0）。

提交前复核补强：正式库比较改用平台Path相等语义，Windows大小写别名同样排除；新增该边界用例先证明原实现会删除合成正式库，再修复。链接测试对旧mtime条件作显式覆盖，不以新链接年龄未达阈值冒充链接保护。共5项新增测试，最终结果以全量为准。

最终5项新增测试均通过；正式库大小写别名修复后只读复核无遗留意见。受锁测试、check_phase0.py和批准清单没有改动。

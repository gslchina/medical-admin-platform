# Step 1.0 内容锁核验

批准清单在第一笔提交85905ef中加入：`docs/phase0/APPROVED_TEST_CHANGES.json`。记录两份测试文件修改后原始字节的完整SHA-256，不忽略空白、不归一化换行。

只允许以下两个路径，不允许仅凭路径放行：

- tests/browser_dashboard_headers.py
- tests/browser_workflow.py

`tools/check_phase0.py`在每次核验时均检查这两个文件的完整内容，即使Git报告没有变化也不跳过哈希。清单必须存在、位于仓库内、不是符号链接，并与HEAD中已经提交的审阅版本一致；版本、基线、算法、文件数量、重复路径与摘要格式均校验。其他既有测试相对原始基线的变化继续拒绝。额外检查暂存区，防止暂存了改动后恢复工作区，从而隐藏即将提交的变化。

原有私有数据追踪检查、check-ignore实测、业务源码三层diff、40张截图哈希与时区检查均保留。报告中的existingTestDiff改为明确的“approved SHA-256-locked changes”，不虚报为零；businessDiff仍为空。

## 实际验证

```powershell
.\.venv\Scripts\python.exe -B tools/check_phase0.py
.\.venv\Scripts\python.exe -B docs/phase0/STEP1_0_LOCK_CHECKS.py
```

结果：合法内容放行，9个反例全部拒绝，文件前后摘要完全相同。反例全部在内存中模拟，没有编辑／还原测试文件，没有接触真实资料：

1. 卡头测试文件增加一个换行字节。
2. 工作流测试文件增加一个换行字节。
3. 未提交的批准清单变化。
4. 批准清单缺失。
5. 第三个既有测试文件变化。
6. 仅暂存区变化。
7. Git报告无diff时批准文件仍有字节不一致。
8. Git命令失败。
9. 即使模拟清单已提交，也不能扩展到第三个测试路径。

详细消息及正例结果见STEP1_0_LOCK_RESULTS.json。只读复核未发现范围偏离或放宽其他断言；B03仍保持原样。

## 使用边界

SHA-256按原始字节计算：换行、空格等变化也会拒绝。后续若需批准新内容，必须再次审阅并明确更新批准清单；工具不会自行重算或自动接受。当前两个路径以外的既有测试不因这个机制获得编辑许可。

# Phase 0 未登记错误诊断

首次未登记失败或任何错误触发进程快照、完整回溯与可取得的 setUp 分步计时。快照不采集命令行、密码或业务数据；CPU 为累计秒数，内存为工作集字节，不可读项明确保留为空或 unavailable。

原套件结束后，对每条错误记录的测试 ID 单独运行一次，使用全新测试实例及类级 fixture；不整套重跑，不递归诊断。计时覆盖 Page.goto、Locator.fill/click、Page.wait_for_selector 和 setUp 总计；未覆盖的步骤不得推断耗时。

诊断结果不合入首次统计，不改变闸门退出码。默认报告为 tools/.cache/phase0/FLAKES.md 和 FLAKES.json；只有 --update-baseline 才写 docs/phase0/。无错误时也重写为空报告，防止误读旧记录。

自检：`.venv/Scripts/python.exe -B tools/check_phase0_diagnostics.py`。合成测试首次失败、诊断通过，验证记录存在且原闸门仍为 1。工具自检本身验证成功则退出 0。

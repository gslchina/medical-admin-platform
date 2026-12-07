# Step 1.0 最终报告

完成授权范围内的断言更新与精确内容锁。B03因用户指定的40px条件不满足，原断言保留，未修改任何业务源码。

## 断言diff及依据

完整逐行diff：STEP1_0_ASSERTIONS.patch；原失败记录继续保留在docs/DISCREPANCIES.md。

| 条目 | 实际改动 | 依据／结果 |
|---|---|---|
| B01 | 卡头汇总颜色期望改为rgb(15,23,42)，非卡头仍检查原蓝色；字号／单位断言不改 | 用户明确指定的v1 §2.2现行深色汇总设计；定向通过 |
| B02 | 复用B01方法，无独立代码改动 | browser_summary_cards.py不改；定向通过 |
| B03 | 零改动；保留≤320px、等高、.cockpit-bars滚动与坐标轴断言 | 40px条件不满足，继续登记失败 |
| B04 | 6→7，增加七项名称与严格顺序断言 | 实际DOM核对一致后修改；定向通过 |
| B05 | 循环内、退出重登录后两处6→7，各增加严格顺序断言 | 保留账户操作和布局断言；定向通过 |

AST对比确认只改变三个已授权方法；B03方法整体不变，其他方法与其他断言未修改。批准清单记录两份文件最终完整原始字节SHA-256。

实际导航：**全院总览 → 日常办公 → 科室管理 → 病区与床位 → 新员工轮转 → 院内通讯录 → 数据管理**。

## B03测量与截图

复用原25科室fixture和操作流程，固定2026-11-16T12:00:00+08:00。三卡均无实际内部滚动、无检测到的内容裁切；但1920、1440、1280的职称与近期安排卡净空超过40px。

| 视口 | 职称结构净空 | 床位资源净空 | 近期安排净空 | 总判定 |
|---|---:|---:|---:|---|
| 1440×1050 | 149.5px | 29.5px | 218px | 不放行 |
| 1920×1080 | 159.5px | 29.5px | 218px | 不放行 |
| 1440×1080 | 149.5px | 29.5px | 218px | 不放行 |
| 1280×1080 | 149.5px | 29.5px | 218px | 不放行 |
| 1024×1080 | 21px | 29.5px | 11px | 此视口满足，整体仍不放行 |

1440×1050三卡外高均493px，clientHeight／scrollHeight均491／491，卡片overflowY=hidden；近期安排body为auto但scrollHeight=clientHeight，无实际内部滚动。五视口逐卡完整尺寸、body属性、滚动和裁切列表见STEP1_0_B03_MEASUREMENTS.json与STEP1_0_REPORT.md。

截图为step1.0-b03-1440x1050.png及四档step1.0-b03-{宽}x1080.png，共356,477字节。全量复跑另复现40张Phase0截图，总5,094,490字节；两组合计约5.20MiB，未超过10MiB。没有为通过测试改变任何页面样式。

## 内容锁

APPROVED_TEST_CHANGES.json在第一笔提交85905ef中固定。check_phase0仅允许其中两份测试文件的完整原始字节哈希，且清单须与HEAD已提交版本一致。任何后续字节变化、其他既有测试变化、额外批准路径及仅暂存区变化仍报错，不自动更新摘要。

正例通过；9个内存模拟篡改反例全部拒绝，测试文件与清单前后摘要不变。详见STEP1_0_LOCK_REPORT.md、STEP1_0_LOCK_RESULTS.json。原有数据忽略、敏感路径、业务diff、截图哈希和时区检查保留。

## 实际命令与全量结果

```powershell
.\.venv\Scripts\python.exe -B docs/phase0/STEP1_0_B03_PROBE.py
.\.venv\Scripts\python.exe -B tools/run_phase0.py --suite existing --part browser --match responsive_header_geometry_and_synthetic_screenshots --skip-screenshots
.\.venv\Scripts\python.exe -B tools/run_phase0.py --suite existing --part browser --match five_width_screenshots_and_footer_alignment --skip-screenshots
.\.venv\Scripts\python.exe -B tools/run_phase0.py --suite existing --part browser --match cockpit_visual_match_layout_and_navigation --skip-screenshots
.\.venv\Scripts\python.exe -B tools/run_phase0.py --suite existing --part browser --match top_navigation_and_account_menu_work_on_desktop_and_mobile --skip-screenshots
.\.venv\Scripts\python.exe -B docs/phase0/STEP1_0_LOCK_CHECKS.py
.\.venv\Scripts\python.exe -B tools/run_phase0.py
```

| 范围 | 通过 | 预期失败 | 普通失败 |
|---|---:|---:|---:|
| 后端113项 | 111 | 2 | 0 |
| 浏览器150项 | 140 | 9 | 1（B03） |
| Node15项 | 15 | 0 | 0 |
| 合计278项 | **266** | **11** | **1** |

完整命令**退出码1**。无错误、无unexpected success、无未登记失败；smoke通过；40张截图无pageerror，内容锁检查通过。B01/B02/B04/B05从原失败转为通过；没有将B03改为expectedFailure或跳过。

原始结果见STEP1_0_FULL_RESULTS.json与RESULTS-all.json。其他业务差异D1–D6及11项预期失败未改。

## 提交与边界证明

第一笔：85905ef，`test(phase1.0): align stale assertions with confirmed design`，含批准清单。

第二笔：`test(phase1.0): lock approved test changes in check_phase0`，包含内容锁、核验与本次全量报告。

```powershell
git diff --stat baseline-before-overhaul..HEAD -- medical_admin/
```

实际输出为空：

```text
```

工作区／暂存区的medical_admin/差异也为空。未读取真实数据库、auth.json、backups或真实附件；没有安装依赖或联网下载。未处理B03布局，需后续另行确定业务页面调整范围。

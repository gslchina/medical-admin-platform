# 医务工作台底层维护核验

2026-12-24，分支 `main`，HEAD `1b812ea2828b586698cc203ce112ca33b02d583e`。基于本轮开工时的未提交工作区继续维护。[上轮](../phase9/MAINTENANCE.md)的预检、提醒、交接机制与七处保护调整保留。原工作区没有暂存、提交、推送、安装或发布操作。

## 本次结果

**全量未通过。** 最终主套件 775 项，771 通过、1 跳过、3 失败。三项失败均出在受保护的旧十入口预期。最终输入摘要为 `3220ffb6c72c83ac4bf470bad64b197cdaa416a2e81da07c012171267ff6a76b`，原始报告 SHA-256 为 `ddf8903c3d5e2227514e5db9d3ba154cce3ecb0ce15edcf8988825bedcf02a3d`。

| 层次 | 最终结果 |
|---|---|
| 后端 | 436 项，435 通过。仅 `test_restore_cleanup.RestoreCleanup.test_formal_database_case_alias_is_never_swept` 因 Windows 文件身份特性跳过 |
| 浏览器 | 339 项，336 通过。3 项首败的诊断复跑仍失败。无意外通过或缺失登记用例 |
| 其他检查 | 主站 Node 15 项、主站冒烟通过，40 张截图无页面错误。独立协作端 Node 4 项、浏览器 6 个场景通过。独立补验不计入主套件总数 |
| 正式保护 | 33 个允许路径，14 条审批记录，13 项忽略检查和 40 张基线截图核对通过。未发现被跟踪的私有路径 |

十一入口仍按主规范运行。[实装视觉对照](视觉核对.md)覆盖总览、办公、备份、恢复和病历质控。[机器可读记录](verification.json)保存两次全量的输入与报告摘要、各项结果和本轮文件清单。测试均使用临时合成资料，服务只监听本机回环随机端口。没有访问正式服务、真实库、附件、备份或凭据。

## 改动与核对位置

| 范围 | 负责文件 | 变化 |
|---|---|---|
| 开发与交付 | [分组入口](../../tools/verify.py)、[环境](../../scripts/check_build.py)、[构建版本](../../scripts/requirements-build.txt)、[Mac](../../scripts/build-macos.sh)、[Windows](../../scripts/build-windows.ps1) | 分组执行、同源副本、逐文件摘要、版本差异和分步结果。复用原平台工具版本 |
| 模块和资源 | [声明](../../medical_admin/modules.py)、[服务](../../medical_admin/server.py)、[暂存](../../tools/package_static.py)、[便携版](../../scripts/build-windows-portable.py)、[包内自检](../../scripts/packaged_smoke.py) | 引导信息、静态路由和打包共用资源清单。按原 URL 提供资源，主页面按登录状态返回，评审页不入包。安装包逐项比对公开资源原字节 |
| 数据与恢复 | [迁移](../../medical_admin/migrations.py)、[存储](../../medical_admin/db.py) | 培训、会诊、医疗技术与授权、病历质控共用版本读取、恢复、校验及撤销依赖登记。保留原有差异，例如撤销不重验会诊、培训依赖检查不重读文件。没有新增数据库版本或修改口径 |
| 页面与退出 | [工作区](../../medical_admin/static/workspaces.js)、[主页面](../../medical_admin/static/app.js)、[备份及设置](../../medical_admin/static/data-tools.js)、[办公](../../medical_admin/static/office.js)、[说明布局](../../medical_admin/static/office.css)、[质控](../../medical_admin/static/quality.js) | 标题按侧栏和旧书签解析，入口按登记加载。离开后忽略旧请求。普通切页保留本次会话的办公草稿，退出检查未保存内容和待处理操作。服务确认成功后清理，失败可重试，强制锁定仍丢弃草稿 |
| 普通测试 | [工作区](../../tests/browser_workspace_lifecycle.py)、[跨模块](../../tests/test_module_integration.py)、[开发工具](../../tests/test_verification.py)、[资源](../../tests/test_qc_packaging.py)、[范围](../../tests/test_quality_scope.py)、[质控](../../tests/browser_quality.py) | 以独立合成预期检查登记、恢复、退出与构建。普通质控验收复用普通导航测试的标准，避免在旧十入口清单上再插入一项 |
| 维护说明 | [开发指引](../DEVELOPMENT.md)、[源码索引](../ARCHITECTURE.md)、[交接](../CURRENT_STATUS.md)、[差异](../DISCREPANCIES.md) | 汇总日常命令、首次失败、验证边界和下一步 |

## 保护边界

[运行器](../../tools/run_phase0.py#L450)在本轮起点与当前之间仅有下列已批准插入。原有七处调整作为起点。二进制核对保留 CRLF。起点 SHA-256 为 `e443c0035e3e0c3a7da9d44da3080596254613347ef9026813e1de7a5fdbdb46`，获批后为 `8ebd763f1bf339320c2b66e249e942aa756efd5a23fb1ee8903e8f5dd393dd3e`。

~~~diff
 INTEGRATED_SOURCE = TEN_SOURCE | {
+    'medical_admin/modules.py', 'medical_admin/static/workspaces.js',
~~~

新增两项只适用于既有整合边界之后。隔离副本在未跟踪和暂存状态均验证接纳这两个路径，额外未登记路径仍拒绝。普通范围测试另查工作区、未跟踪、暂存、相似文件名、历史与侧支。未改 `tools/check_phase0.py`、受锁测试、审批登记、公式、基点、基线或主规范。

## 首次失败与修正

下面的定向测试使用 `python -B -m unittest -v` 加表列模块名。命令在验收环境中执行，项目、`tests` 和 `tools` 指向相应工作版本。运行器保留首次判定，诊断复跑未替代结果。

| 步骤 | 证据与处理 |
|---|---|
| 改前 | `test_qc_packaging test_phase2_package test_packaging_inputs test_macos_build_environment test_windows_build_environment test_1c_migrations test_backup_pool test_quality test_quality_cases test_technology test_operation_safety test_http browser_quality browser_operation_safety browser_1b_idle_session` 共 104 项通过 |
| 数据 | 新增 `test_module_integration` 首次退出 1，三项分别因缺模块登记或汇总路径 404 出错。实现后通过。再与迁移、备份、培训、会诊、技术、质控、HTTP 和原登录来源测试一起复验，95 项通过。旧库恢复、含四类业务记录的完整恢复和最后一步人为失败回滚均按历史与业务数据核对 |
| 资源 | 首次缺引导元数据，未登记脚本被带入，缺失资源未中止，退出 1。改为白名单和复制前核对后，`test_qc_packaging test_phase2_package test_packaging_inputs test_module_integration` 共 12 项通过。独立保护测试另有 18 项通过 |
| 退出与恢复 | 首次 5 项中 4 项失败，涉及两个页面的草稿、请求中退出、备份漏列质控。修正后 49 项相关回归通过。追加用例发现重复备份、未保存设置、退出等待期间可编辑三项失败。另一次故障注入误等网络成功事件而超时，改为明确中断并观察失败事件。45 项关联检查通过。合成文件上传复验确认无效文件返回 400，原记录与办公草稿保留，有效文件返回 200，整库恢复前只确认一次 |
| 工具 | 新入口尚未实现时导入失败。首次不带外部 Git 参数运行模块组退出 2，同样字节有 16 条换行误报。改为在副本中沿用来源仓库的 `core.autocrlf`，加无外部覆盖的回归。另复现便携包没有拦住新增 Python 文件，改为同时核对索引、未跟踪和 HEAD。合成 Git 夹具只在临时目录建立历史 |
| 视觉 | 首次补充备份说明后，1024 和 720 CSS 像素下按钮另起一行。位置测试两项子用例失败。仅调整原有说明样式后，五档均通过。完整证据见[视觉核对](视觉核对.md) |
| 第一轮全量 | 输入摘要 `6a64a169f456848164fd833554f5a0d4ff0a564a74ae89bd33152057bc2d1513`。后端 435 通过、1 跳过，浏览器 333 通过、5 失败。除原三项导航冲突，`browser_person_archive` 两个旧书签用例要求状态等待中及启动失败时仍显示“人员管理”，实测为“全院总览”。修正路由初始化和重试顺序，8 项定向测试通过，再并入日常页面组。原始报告 SHA-256 为 `ccb7177ba2b52224be4a189722c632dc057b732f0cfe3833b719863e57fd4e52` |

## 剩余验收冲突

[旧导航测试](../../tests/browser_workflow.py#L19)列出十入口并在第 28 行要求十项，第 32 行列三个分组。主规范第 2 节和 D4 确定十一入口及“医疗质量与安全”分组。以下三个结果都要保留。

- `browser_workflow.WorkflowBrowser.test_cockpit_visual_match_layout_and_navigation` 与 `browser_workflow.WorkflowBrowser.test_top_navigation_and_account_menu_work_on_desktop_and_mobile` 都在同一数量断言停止。
- `browser_csp_tour.CSPTour.test_whole_application` 的首步复用上述导航测试，后续巡检未执行。已执行路径没有记录应用 CSP 违规，不能据此认定整个巡检通过。

[普通导航验收](../../tests/browser_workbench_navigation.py)覆盖十一入口与四组标题。原 `browser_web_security.WebSecurityBrowser.test_real_chrome_origin_under_both_referrer_policies` 已通过。总览用需登录的 `GET /api/quality/overview` 只读汇总，原 POST 接口仍可使用，权限和判据没有放松。

若后续对齐旧测试，需同时审阅入口列表、数量和分组，确保受保护测试仍有独立预期。[原历史检查](../../tools/run_phase0.py#L189)要求核对原字节、索引、单次历史变更和提交范围。需要另列具体差异并获得保护项、审批记录及必要本地提交权限。本轮不改这些项目，也没有新增失败豁免。

## 可复核命令与平台边界

本机使用已有 Python 3.12.12 验收环境、Playwright 1.66.1、Chrome、Node 22.22.2 和 PyInstaller 6.22.3。`python` 指当前验收解释器，`.venv/bin/python` 指项目日常 Python。构建在项目外同源副本执行，`PYTHON` 指向已有解释器，`MEDICAL_DIST_DIR` 与 `PYINSTALLER_CONFIG_DIR` 分别指向新建的临时输出位置。运行和打包均未安装依赖。

| 实际命令 | 判定 |
|---|---|
| `python -B tools/dev_check.py --plan medical_admin/modules.py --plan medical_admin/static/workspaces.js --json` | 批准前两项均在范围外。实施后退出 1，超范围为 0，提示核对已授权运行器和旧十入口差异 |
| `.venv/bin/python -B tools/verify.py modules`、`.venv/bin/python -B tools/verify.py package` | 分批复验 27 项、21 项通过。未给这两组额外提供 Chrome 或 Git 环境变量 |
| `python -B tools/verify.py lifecycle` | 最终 66 项通过，包括人员深链接、设置修改与撤回、慢退出、重复备份、草稿、恢复和布局 |
| `python -B tools/verify.py all --list`、`python -B tools/verify.py all` | 原 `python -B tools/run_phase0.py --suite all` 退出 1。`node --test tests/qc_suggest.test.js` 和 `python -B tests/browser_qc_portal.py --channel chrome` 均退出 0。首次与最终分别留档 |
| `python -B tools/check_css_colors.py`、`node --check` 逐一检查 `app.js`、`office.js`、`data-tools.js`、`quality.js`、`workspaces.js` | 退出 0。页面色值原有 41 处，上限 60，办公说明仅调整布局 |
| `python -B tools/verify.py version --json` | 退出 1。最终 293 个送测文件中，相对本轮开工版本修改 18 个、新增 7 个。对照 HEAD 的便携版交付输入有 29 项差异，含既有修改。两种计数的范围和比较对象不同 |
| `bash -n scripts/build-macos.sh`、`bash scripts/build-macos.sh --use-existing-env`、`codesign --verify --deep --strict "$APP"` | 退出 0。构建脚本自带的后端验收 435 通过、1 项 Windows 专属跳过。Mac arm64 本地签名验证通过，未公证、未发布 |
| `python -B scripts/packaged_smoke.py --source --upgrade-from "$BEFORE/launcher.py"`、`python -B scripts/packaged_smoke.py "$APP/Contents/MacOS/MedicalAdmin" --upgrade-from "$BEFORE/launcher.py"` | 退出 0。从本轮改前源码的合成资料升级，核对历史、导入导出、会诊加密原档、重启、恢复和关闭。`BEFORE` 为改前隔离副本 |
| `ditto -x -k "$FILE" "$OUT"` 后再查签名并执行 `python -B scripts/packaged_smoke.py "$OUT/MedicalAdmin.app/Contents/MacOS/MedicalAdmin"` | 中文路径解压、签名与自检均通过。另用临时浏览器用例实际操作解压包，1366 × 768 和 390 × 844 各走完十一入口，取消退出保留草稿，确认后仅发一次关闭请求。无页面脚本错误或应用 CSP 违规。该补验不代替受阻的整站巡检 |

最终 Mac 测试 ZIP 为 23,289,639 字节，SHA-256 为 `d8b265a4b5d64b3d4b8fdde4a7a0a4f4a0b5718f166133bc17837dcd384fd967`。压缩包校验和 26 项资源逐字节比对通过，无评审页。附加扫描首次对任意名为 `data` 的目录报警，再次按许可文件扩展名筛选时仍命中两个 macOS 目录元数据项。逐条核对后，所有命中均在 PDF 依赖的许可目录，16 份许可原文与安装依赖一致，其余为目录及 AppleDouble 元数据。仅查本轮生成的测试包，未改正式检查规则。

Windows 便携版输入函数按预期拒绝生成候选包，首批拦住 16 项尚未进入 HEAD 的必需路径。未制作 Windows 包，未在 Windows 实机验收。版本摘要只标识本次工作区，不能代替发布授权或正式版本号。

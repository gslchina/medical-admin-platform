# 源码与测试索引

按任务找首个落点。下面列的是常用入口，完整验收仍按[主规范](../MASTER_SPEC.md)和[开发指引](DEVELOPMENT.md)。测试名相对 `tests/`，可用测试模块名定向运行。

| 需要核对的改动 | 先读哪里 | 容易遗漏的关联与测试 |
|---|---|---|
| 主工作台导航、首页、返回与焦点 | [侧栏](../medical_admin/static/index.html)、[路由和离开保护](../medical_admin/static/workspaces.js)、[启动与会话](../medical_admin/static/app.js)、[共享样式](../medical_admin/static/style.css) | `browser_workbench_navigation`、`browser_workflow`、`browser_quality`、`browser_csp_tour`。查标签、顺序、分组、路由、当前项和窄屏。普通与受保护的预期已按[十一入口导航验收](phase11/导航验收调整提案.md)对齐，仍须分别核对 |
| 页面切换、退出与草稿 | [工作区生命周期](../medical_admin/static/workspaces.js)、[办公草稿](../medical_admin/static/office.js)、[设置与备份](../medical_admin/static/data-tools.js)、[质控](../medical_admin/static/quality.js) | `browser_workspace_lifecycle`、`browser_person_archive`、`browser_operation_safety`。按书签加载、普通切页、取消、保存中、失败、退出、超时锁定分别验证 |
| HTTP、会话、空闲锁定与附件 | [请求入口](../medical_admin/server.py)、[认证](../medical_admin/auth.py)、[附件](../medical_admin/attachments.py) | `test_http`、`test_web_security`、`browser_1b_idle_session`、`browser_attachments`。区分服务端限制、浏览器行为和错误路径 |
| 人员、科室、病区、床位与通讯录 | [Store](../medical_admin/db.py)、[表结构](../medical_admin/schema.py)、[指标](../medical_admin/metrics.py)、[通讯录](../medical_admin/static/contacts.js) | `test_personnel_flows`、`test_department_rollup`、`test_1c_bed_selectors`、`browser_contacts_v2`。按同一生效日核对指标和点击名单 |
| 办公、培训与会诊 | [Office、Training、Consultations](../medical_admin/office.py)、[工作区](../medical_admin/static/office.js)、[简报](../medical_admin/brief.py) | `test_office_workflow_metrics`、`browser_training`、`browser_consultations`、`test_brief`。区分当前态和期间统计，确认附件与历史记录归属 |
| 医疗技术 | [后端](../medical_admin/technology.py)、[前端](../medical_admin/static/technology.js) | `test_technology`、`browser_technology`。同一条技术的台账、详情、下次评价日期一起验 |
| 主工作台病历质控 | [任务与汇总](../medical_admin/quality.py)、[逐份检查](../medical_admin/quality_cases.py)、[VTE](../medical_admin/quality_vte.py)、[页面入口](../medical_admin/static/quality.js)、[交互](../medical_admin/static/quality-ui.js)、[派发](../medical_admin/static/quality-dispatch.js) | `test_quality_cases`、`test_workbench_vte`、`browser_quality`、`browser_inspector_role`。连查首页直达、检查草稿、角色、月报与迁移 |
| 独立质控协作端与共享材料 | [服务](../qc_portal/server.py)、[流程](../qc_portal/workflow.py)、[交换](../qc_portal/exchange.py)、[表单](../qc_portal/forms.py) | `test_qc_server`、`test_vte_exchange`、`browser_qc_portal.py`、`qc_suggest.test.js`。账号和库独立，变更共享表单还要核对主程序打包 |
| Excel、迁移、备份与恢复 | [导入导出](../medical_admin/excel.py)、[迁移与恢复模块](../medical_admin/migrations.py)、[备份](../medical_admin/backup.py)、[数据管理](../medical_admin/static/data-tools.js) | `test_module_integration`、`test_excel_import_preview`、`test_1c_migrations`、`test_backup_pool`、`test_restore_identity`、`browser_data_tools`。核对预览、版本、前置备份、回滚、恢复清单与提示 |
| 本地发布材料 | [模块与资源登记](../medical_admin/modules.py)、[资源暂存](../tools/package_static.py)、[构建工具版本](../scripts/requirements-build.txt)、[离线说明](../scripts/package_guide.py)、[构建预检](../scripts/check_build.py)、[Mac](../scripts/build-macos.sh)、[Windows 便携包](../scripts/build-windows-portable.py) | `test_packaging_inputs`、`test_qc_packaging`、`test_macos_build_environment`、`test_windows_build_environment`。核对依赖、共享资源、交付文件和已提交输入 |
| 开发维护、保护与诊断 | [只读预检](../tools/dev_check.py)、[版本和分组验证](../tools/verify.py)、[正式运行器](../tools/run_phase0.py)、[冻结检查](../tools/check_phase0.py)、[首败诊断](../tools/phase0_diagnostics.py) | `test_dev_check`、`test_verification`、`test_quality_scope`、`test_phase2_scope`、`test_1c_scope`、`test_b03_protection`。先读[授权边界](../AGENTS.md)，保护路径或记录变动须逐处核准 |

## 新增或修改现有模块

1. 先核准产品与源码范围。侧栏的 `data-section` 和链接文字提供分组标识和标题。旧书签与日期策略在 `workspaces.js` 解析，即使业务资料还没返回也要显示目标标题。
2. 动态入口在 `modules.py` 的 `WORKSPACES` 声明脚本和附属资源。服务端引导信息、资源路由、构建和包内自检共用登记。仅供评审的文件与登录外壳单独处理。新增入口时核对独立的资源和导航验收预期，避免从生产清单生成预期。
3. 仅展示内容的模块可提供 `render(loading)`，有草稿或待处理请求的页面用 `create(loading)` 返回本次访问的 `start()` 和 `state()`。后者只返回 `busy` 和 `dirty`。切页后检查原容器仍连接，退出和强制锁定时释放会话内状态。
4. 培训、会诊、医疗技术与授权、病历质控在 `migrations.business_modules()` 登记名称、版本读取、恢复、存储校验和撤销依赖。基础医疗、办公主表、历史序列仍按原顺序处理。维护数据模块时同时核对旧库、混合模块整库、恢复失败回滚与界面提示。

## 遇到跨文件改动

开发者用[协作工具](../tools/coordination.py)的 `plan` 查拟改文件。共享接口的写入范围及建议验证组集中在[影响规则](../tools/impact.py)。主程序仍以 [modules.py](../medical_admin/modules.py) 的资源声明、[migrations.py](../medical_admin/migrations.py) 的迁移登记为准。开发协作工具不参与业务运行和打包。

公共改动只由一项任务负责。其他模块保留各自的实现和测试，在任务记录中说明依赖及兼容要求。公共改动完成后，从包含双方改动的同一份输入做关联复验。按[操作说明](COORDINATION.md)移交公共部分，避免各自修改同一份登记表。

新增主程序文件先查拟用路径，再查调用方、数据保存与恢复、测试收集方式和安装包清单。新增页面还要查所有入口与离开路径。只更新实际受影响的部分，已批准范围之外的事项记入[当前交接](CURRENT_STATUS.md)供下一步决定。

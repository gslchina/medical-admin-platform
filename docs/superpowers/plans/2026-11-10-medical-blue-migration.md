# 冷灰蓝全局视觉迁移实施计划

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [x]`) syntax for tracking.

**Goal:** 将现有医务工作台与登录页统一迁移到用户提供的冷灰蓝设计规范，保持查询和维护体验完整。

**Architecture:** 沿用原生 HTML/CSS/JavaScript、现有导航和页面结构。以 style.css 为共享变量与组件样式入口，login.css 负责登录专属布局；清理历史主题冲突，避免继续追加整套覆盖层。先统一组件，再核对所有业务页面。

**Tech Stack:** Python HTTP 服务、原生 HTML/CSS/JavaScript、Playwright、unittest；不增加运行依赖或在线资源。

**Spec:** `docs/superpowers/specs/2026-11-10-medical-blue-design.md`（用户附件原文）。原文“本轮只定义规范”记录原始交付范围，本计划依据用户随后“按新的规范执行，你订下计划”安排后续页面迁移；计划制定时仅保存规范；用户批准执行后已完成页面迁移，结果见 docs/冷灰蓝迁移验收-20261110.md。

## Global Constraints

- 用户新规范是本次视觉迁移依据，替代旧铁木赤铜视觉；业务口径、六个主导航、已有布局与交互继续保留。
- 白色导航与卡片、#f4f7fb 全局背景、#0f172a 主文字、#2563eb 交互蓝；木纹、羊皮纸、金属边框和复古渐变退出。
- 完整保留原文变量名和值；正文14px、标签13px、辅助12px、电话18px，窄屏正文和输入控件16px、常用控件至少44px。
- 使用系统字体、等宽数字；电话、床号和工号保留文本和前导零，不加千位分隔符。
- 可点击的零值使用交互蓝，非交互零值使用 --color-text-zero；失效灰只用于真正禁用内容。
- 不调整数据库、正式资料、密码、API、统计与日期口径；不引入 React、Tailwind、在线字体或双主题。
- 保留现有六个未提交文件的快速联系工作，禁止覆盖或重置。测试只使用临时数据库。

## Review Focus

- 高优先级旧选择器或!important造成局部深棕、浅字白底：逐类检查计算样式和截图。
- 可点击零值、禁用按钮、选中状态混淆：验证语义与视觉状态一致，状态同时有文字。
- 电话18px、长科室路径、多号码与长备注导致窄栏溢出：验证折行、按钮与信息完整。
- sticky标题、核对弹窗底部操作和200%缩放遮住焦点：验证滚动与键盘操作。
- 登录页同时加载login.css与style.css：分别检查首次设置、登录及错误状态，防止级联回退。

## 迁移方式

采用“共享变量与组件 → 页面覆盖 → 完整回归”的顺序。仅追加覆盖虽快，但会保留多代主题冲突；整体重写页面会扩大业务风险。因此清理旧主题表现规则、保留结构和事件接口。此为实施建议，不新增页面设计方向。

### Task 1：建立可追溯基线与统一变量

**Files:** `medical_admin/static/style.css`、`docs/界面设计约定.md`、`tests/browser_workflow.py`；参照已保存的规范。

**Interfaces:** 共享CSS变量采用规范原名；现有DOM标识、事件属性、API不变。

- [x] 记录执行时git状态与差异，确认快速联系未提交修改完整；保存合成数据的桌面与窄屏基线截图。
- [x] 盘点style.css和login.css中的主题块、旧变量、硬编码色、字体、渐变、阴影及!important；按布局与视觉区分，避免删掉布局约束。
- [x] 在WorkflowBrowser增加主题定向用例：应用背景计算值为rgb(244, 247, 251)，导航/容器为白色，当前导航浅蓝，键盘焦点可见；先运行确认旧主题不满足。
- [x] 将规范的完整:root与760px断点纳入style.css；把现有使用者迁移到新变量，过渡别名只用于尚未处理的规则，后续消除旧视觉语义。
- [x] 重写docs/界面设计约定.md的视觉部分，保留业务分工和维护要求，并记录采用新规范。
- [x] 运行主题定向用例与node语法检查；检查差异中未误改快速联系功能。

### Task 2：统一基础组件、登录与弹窗

**Files:** `medical_admin/static/style.css`、`medical_admin/static/login.css`、`tests/browser_workflow.py`；必要时调整`login.html`、`index.html`的展示标记。

**Interfaces:** 使用Task 1共享变量；保留dialog原生语义、关闭顺序、busy保护和表单事件。

- [x] 迁移导航、标题、卡片、按钮、搜索、输入框、下拉、表格、标签、提示、toast、弹窗和遮罩，移除对应旧主题规则。
- [x] 清理登录页硬编码主题；首次设置、登录、错误反馈使用同一套变量，避免依赖stylesheet加载顺序偶然覆盖。
- [x] 统一14/13/12px层级、系统字体、圆角、轻阴影、4/8px间距；大面积容器使用12px圆角，弹窗16px，控件8px。
- [x] 明确hover/active/selected/disabled/focus状态；窄屏input/select/textarea显式16px，按钮及关闭控件触摸目标至少44px。
- [x] 定向验证登录、未保存放弃确认、核对返回保留字段、重复提交拦截、外部点击只关顶层和拖选不误关；保存1440/1366/390截图。

### Task 3：覆盖业务页面与边界内容

**Files:** `medical_admin/static/style.css`、`medical_admin/static/app.js`（仅展示必要修改）、`tests/browser_workflow.py`。

**Interfaces:** 保留现有六个导航路由、data属性、统计、筛选、排序、导出和复制处理接口。

- [x] 按顺序检查全院总览、科室管理、病区与床位、轮转安排、院内通讯录、数据管理；包括详情、历史、快捷维护、批量操作、导入导出与备份窗口。
- [x] 保留总览快速联系三列、默认6条/搜索10条、日期查询、复制和多号码用途；采用规范电话字号，空间不足时换行，不缩小文字或隐藏字段。
- [x] 科室目录改白底与浅蓝选中；表格和表单分区以分割线组织，消除多重阴影和复古装饰。
- [x] 数值、电话、工号和床号应用tabular-nums lining-nums；可点击名称/数字与非交互数据区分，零值不得呈现禁用错觉。
- [x] 为长路径、长号码、用途文字、前导零、零值链接、空列表、错误和禁用状态增加或复用合成场景；断言内容完整、操作可用、容器不横溢。
- [x] 在1440、1366、390宽度和桌面200%缩放检查；表格可在自身容器滚动，页面及弹窗不得意外横向溢出，焦点和底部操作可见。

### Task 4：验收、记录与交付

**Files:** `README.md`、`docs/接手指南.md`、`docs/reviews/medical-blue-20261110/`（新建合成截图和验收记录）。

- [x] 运行`.venv/Scripts/python.exe -m unittest discover -s tests -v`，应全部通过；接手基线为73项。
- [x] 设置CHROMIUM_PATH为本机Chrome路径，运行`.venv/Scripts/python.exe tests/browser_workflow.py -v`和`.venv/Scripts/python.exe tests/browser_smoke.py`，应全部通过；接手基线为67项工作流及完整smoke。
- [x] 运行`node --check medical_admin/static/app.js`与`git diff --check`，应无错误。
- [x] 按web-design-guidelines进行界面、标签、键盘、焦点与可访问性审查；测量实际文字/控件状态对比，逐张查看截图，修复后复测受影响项。
- [x] 检索并人工核对剩余旧主题色、纹理、渐变、宋体标题和旧变量；保留的语义色须有明确用途，避免仅通过截图判断清理完成。
- [x] 更新README截图、接手指南和验收记录，写清运行环境、实际通过数量及未验证平台；不把模拟窄屏说成真实手机验收，不声称已有最新安装包。
- [x] 复查原有快速联系差异完整，按用户后续“提交GitHub”的授权提交并同步代码、文档和合成截图；未更新安装包。最终报告改动范围、验证结果和安装包状态。

## 完成标准

六个主页面、登录及所有弹窗统一使用新规范；业务功能与历史数据口径不变；旧装饰主题退出；工作流、smoke、语法及差异检查通过；桌面/窄屏/缩放视觉证据齐备。执行建议在本会话逐项推进，完成每阶段后核对结果。

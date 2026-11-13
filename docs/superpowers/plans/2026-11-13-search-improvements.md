# Search Improvements Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [x]`) syntax for tracking.

**Goal:** 实现两个入口共用匹配规则、准确排序和完整结果访问。
**Architecture:** 独立离线search.js仅处理日期快照与查询，app.js负责两个入口的展示与展开状态；现有通讯录列表规则保留。
**Tech Stack:** 原生JavaScript/CSS，Node内置test，Python unittest及Playwright Chrome。
**Spec:** docs/superpowers/specs/2026-11-13-search-design.md

## Global Constraints
- 不新增依赖、数据库迁移或正式数据修改；保留当前样式、日期快照与详情/复制入口。
- 分词AND，号码单字段匹配；全局每组5条、追加10条；快速联系搜索首显10条、追加10条，空输入展示全部公用电话。
- 当前目录新建feat/search-improvements分支执行；用户已经确认设计并要求执行，不重复请求计划批准。改动留在功能分支，不自动推送。

## Review Focus
- 停用关联不能遮蔽在职人员或污染默认号码；测试来源过滤与合并。
- 同号码不同联系人保持独立；测试去重键。
- 中文输入法、重绘及展开不丢焦点；浏览器测试。
- 历史日期重置展开，切换状态不泄露停用来源；浏览器测试。
- 长号码/长名称在390宽度不溢出；截图及几何测试。

### Task 1: 共用搜索引擎
**Files:** Create medical_admin/static/search.js, tests/search.test.js; modify index.html及server.py静态白名单。
**Interfaces:** MedicalSearch.search(query, view, {mode='global',includeInactive=false})返回按相关度排序的记录，含entity,id,label,context,reason,active及带来源状态的channels；MedicalSearch.quickContacts(view,query)返回兼容通讯录字段的记录。
- [x] 写Node行为测试：分词、排序、号码、显式字段、停用来源、聚合、历史及前导零。
- [x] 运行node --test tests/search.test.js，确认新能力缺失导致失败。
- [x] 实现引擎与离线资源加载。
- [x] 运行测试至全部通过，检查JS语法。

### Task 2: 两个入口展示
**Files:** Modify app.js/style.css; create tests/browser_search.py（复用现有WorkflowBrowser装置，不重复执行继承用例）。
**Interfaces:** 消费Task 1结果；以data-search-group/data-search-more及data-quick-more标记测试和展开操作。
- [x] 写浏览器失败测试：分类/状态/更多、快速联系排序与复制、多词、日期、输入法、窄屏。
- [x] 运行并确认失败。
- [x] 接入引擎、分类/原因/号码展示、筛选、展开和日期重置；保持输入焦点及IME行为。
- [x] 运行新浏览器测试与既有搜索/快速联系回归。

### Task 3: 验证与交付
**Files:** 更新README、使用说明、接手指南及搜索验收文档；生成合成搜索截图。
- [x] 运行完整后端、完整浏览器、新搜索浏览器、smoke、Node测试及JS语法/差异检查。
- [x] 检查桌面和390截图，运行一次Impeccable detector与界面规范检查。
- [x] 独立只读代码审查，修正实际问题并针对性复验。
- [x] 更新执行记录及文档，汇报分支、验证与运行边界。

## 执行记录

- Task 1完成：共用引擎11项Node测试通过；初始7项红灯，审查新增整句排序、短号分隔、同科室排序3项先失败再通过。
- Task 2完成：新增浏览器验收覆盖分组、46条展开、状态来源、日期、组合查号、号码复制、IME、长文本及分隔符用途。
- Ruling：在当前目录创建独立功能分支执行，沿用本地8765源码入口；没有创建额外工作树或改写正式资料。用户已确认设计并要求执行，不再要求计划审批。
- Ruling：完整姓名同层级优先于分词总分；其他号码中的短号按边界分开，仅识别出的号码格式可合并空格；这是防止凭空拼号所需的保守规则。
- Ruling：不自动提交/推送本轮功能，避免沿用此前已完成的11月12日交付动作。

- Task 3完成：86后端、93既有浏览器（修正后复验307.145秒）、5新增浏览器、11 Node与完整smoke通过；独立复核无剩余Important/Critical，截图/文档/资源已核对。末轮补充未定科/机动床位可见名称，由新增Node红绿回归及smoke验证。

- 最终焦点补记：新增几何断言复现展开后焦点被内部滚动区裁切，移除该操作的preventScroll以使用浏览器原生焦点滚动，完整新增浏览器套件复验。

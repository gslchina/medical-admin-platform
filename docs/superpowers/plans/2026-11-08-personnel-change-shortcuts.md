# 人员日常变动维护实施计划

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** 从人员详情直接维护调科、职称职务或在职状态，减少寻找字段，保留完整档案与历史。
**Architecture:** 在现有人员详情上方增加三个快捷入口，复用openEditor、目标日期基线、预检和revision。只把本次相关字段展开，其余档案可展开核对；不新增API或数据库字段。
**Tech Stack:** 原生JS/CSS、Python3.12、SQLite、Playwright。
**Spec:** 本轮用户批准继续优先优化人员维护；沿用 docs/界面设计约定.md 与 docs/新Skill项目评估与优化规划-20261108.md。

## Global Constraints
- 六个导航、已确认风格、辅助记录位置、人员统计口径不变。
- 普通维护默认今天生效，历史查看不恢复旧职称或旧联系方式。
- 不自动退休或离职；用户选择具体状态，核对差异后再次确认。
- 原有主任、轮转、脱岗关联校验继续执行，不绕过保护。
- 新建档案、普通维护、正式定科、历史纠错保留原表单行为。

## Review Focus
- 折叠字段完整保留，不因任务表单清空档案。
- 查看旧日期但今天变更时，读取今天完整基线。
- 退休/离职被关联规则拒绝时不能写入任何资料。
- 日期切换后保留维护模式，并让用户选择保留或放弃修改。
- 必填字段在折叠区不完整时能展开并聚焦，避免浏览器校验无法定位。

### Task 1: 快捷人员变动
**Files:** medical_admin/static/app.js、tests/browser_workflow.py。
**Interfaces:** personChangeModes声明各模式label/fields；openEditor的options.personChange保存到editorContext，仍完整提交schema字段。
- [x] 新增真实浏览器调科、职称职务、退休、主任拒绝场景，先观察失败。
- [x] 人员详情顶部增加快捷入口。任务字段优先，其余档案折叠，清楚标识当前人员和生效日。
- [x] 原生表单invalid捕获展开相关折叠区，直接聚焦首个任务字段。
- [x] 跑针对性测试，确认完整字段和历史未损坏。

### Task 2: 视觉、回归与源码交付
**Files:** style.css、docs/人员日常变动验收-20261108.md。
- [x] 复用当前语义色板、字体、按钮；1440/1366/390截图确认入口和表单无横溢。
- [x] 运行完整后端、浏览器和smoke；一次机械检测；独立只读审查。
- [x] 将本轮差异同步回源码，核对字节一致；不推送、不更换正式程序、不修改业务资料。

## Progress

Ruling: 继续使用现有隔离工作区，保留上一轮尚未提交的源码优化。对比基线保存在 /tmp/medical-personnel-baseline，交付只同步本轮实际修改的文件。
Task 1: complete — 5项真实浏览器场景先失败后通过，全部47项通过。
Task 2: complete — 60后端、47浏览器、smoke、9表单视图、独立审查通过；同步源码。

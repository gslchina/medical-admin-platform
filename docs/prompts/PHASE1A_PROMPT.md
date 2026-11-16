# Phase 1A · Web 安全（给 Codex 的指令）

**前置条件：** Step 1.0 已完成并提交，`tools/run_phase0.py` 退出码为 0（失败 0，仅剩已登记的预期失败）。未满足则停止并报告。

把下面“指令正文”整段发给 Codex。第一次只让它出计划。

---

## 指令正文

先阅读 `AGENTS.md` 和 `docs/MASTER_SPEC_v2.md`（重点：§6.3、§7 的 1A 行、§8 安全与交付行）。

**目标：** 为本地服务补齐 Web 层安全：响应头与 CSP、`Host` 校验、附件类型与下载名加固、统一输出转义，并用测试固定。**不改变任何业务口径、页面视觉或功能行为。**

**依据：** Master Spec v2 §6.3、§3.9、§7 Phase 1A。

**允许修改：** `medical_admin/` 中与响应头、请求校验、附件类型、转义相关的服务端与静态资源文件（计划中逐一列出）、`tests/`、`tools/`、`docs/`。

**禁止：**
- 修改任何附录 A 4.6 的公式、业务字段、数据库结构。
- 改变页面视觉、布局、文案（登录页文案除外，见 Phase 1B）。
- 引入新依赖、联网资源、框架或编译链。
- 读取或触碰真实数据；测试只用临时库和合成数据。
- 为了让 CSP 通过而关闭 CSP 的关键指令（如加入 `'unsafe-inline'` 到 `script-src`）。

### 第 0 步：只读盘点（先做，输出到 `docs/phase1/1A_AUDIT.md`）

逐项回答，并给出文件与行号：

1. 当前所有 HTTP 响应的安全相关头有哪些？静态页、`/api`、附件下载分别是什么？
2. 现有来源检查与写入 token 的实现位置；`Host` 头目前是否校验？
3. 前端中用 `innerHTML`／`insertAdjacentHTML`／`outerHTML` 拼接内容的位置，各自是否包含用户可输入内容；是否已有集中转义函数及其覆盖是否完整。
4. HTML 中是否存在内联 `<script>`、内联事件属性（如 `onclick=`）、内联 `style=` 属性；各有多少处。
5. 附件上传的类型判定方式（扩展名、MIME、文件头）；是否允许 SVG；预览与下载分别如何返回 `Content-Type`／`Content-Disposition`。
6. PDF 与图片、TXT 的预览方式（iframe、object、img、fetch+blob 等）。
7. 下载文件名如何生成，是否净化了路径分隔符、引号、控制字符、换行。
8. 现有测试里与安全相关的覆盖有哪些。

### 第 1 步：输出实施计划（不改代码）

计划需包含：

- 拟新增的响应头清单与取值，及每个头的理由。
- **CSP 落地策略：** 先以 `Content-Security-Policy-Report-Only` 加测试侧违规收集（浏览器 `securitypolicyviolation` 事件），跑完整浏览器套件，列出全部违规；逐类处理内联脚本、内联事件、内联样式；全部清零后再切换为强制模式。若内联样式数量很大，说明例外清单与分步方案，不得为了省事放开 `script-src`。
- 目标策略基线：`default-src 'self'`；`script-src 'self'`；`object-src 'none'`；`base-uri 'none'`；`frame-ancestors 'none'`；`form-action 'self'`；`img-src 'self' data: blob:`。PDF 预览方式必须在该策略下可用，并说明采用的方案。
- `Host` 校验规则：仅接受本机主机名（`127.0.0.1`、`localhost`）加实际监听端口；测试使用端口 0 的场景如何兼容；拒绝时返回的状态码。
- 附件规则：类型白名单；拒绝 SVG（扩展名与内容双重判断）；已存在的不合规文件如何安全返回（强制 `attachment` 下载并使用 `application/octet-stream`）；预览仅限 PDF、位图图片、TXT；`X-Content-Type-Options: nosniff`；下载名净化（含 RFC 5987 `filename*`）。
- 转义方案：集中函数或 DOM 文本 API 的落地范围与迁移顺序；列出需要改动的 `innerHTML` 位置。
- 测试方案：响应头测试；非法 `Host` 被拒；SVG 上传被拒；XSS 载荷测试（见下）；CSP 违规为零的浏览器回归。
- 风险与回退方式；预计的提交拆分。

### 测试要求

**XSS 载荷**至少包含：`<img src=x onerror="window.__xss=1">`、`"><script>window.__xss=1</script>`、`'` 与 `"` 混合、`</textarea>`、超长字符串。覆盖所有用户可录入并显示的字段，至少：人员姓名、工号、职务、备注；科室名与别称；楼幢、病区名；通讯录姓名与备注；办公事项标题、说明、阶段备注、负责科室文字；附件原名与备注。断言：载荷以**字面文本**显示，`window.__xss` 未被设置，页面无 CSP 违规。

### 提交拆分建议

1. 响应头与 CSP（Report-Only）及违规收集测试。
2. `Host` 校验与附件规则。
3. 转义集中与 XSS 测试。
4. 违规清零后，CSP 切换为强制模式。

每个提交独立可回退；每步结束运行 `tools/run_phase0.py`，不得出现新失败。

### DoD

- 响应头测试通过；非法 `Host` 被拒；SVG 上传被拒；既有不合规附件只能下载。
- XSS 载荷测试覆盖上述字段并全部通过。
- 全站浏览器回归在强制 CSP 下无违规，既有测试无新增失败。
- `git diff` 中无公式、数据库结构、视觉相关改动。
- 最终汇报包含：变更范围、实际执行命令与结果、CSP 违规清零证据、与 Spec 的差异、未解决限制，并附 `git diff --stat baseline-before-overhaul..HEAD -- medical_admin/` 的文件清单（此阶段允许非空，但须逐文件说明理由）。

**第一步现在就做：先写 `docs/phase1/1A_AUDIT.md`，再输出实施计划，不改业务代码，等我确认后再实施。**

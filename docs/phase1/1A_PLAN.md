# Phase 1A 实施计划（待确认，未实施）

日期：2026-11-17。依据 MASTER_SPEC_v2.md §6.3、§7 的 1A、§8，以及同目录 1A_AUDIT.md。用户确认前停止在本文；本计划不授权开始实施。

## 目标、范围与不变项

补齐已存在的 Web 防护，不重复造 Host/来源/token 规则；不改公式、业务字段、数据结构、业务流程、导航、视觉与附录 A 口径，不读真实资料。保持 127.0.0.1，不加框架、依赖、联网字体或编译链。所有文本读写显式 UTF-8。受哈希锁的 tests/browser_dashboard_headers.py、tests/browser_workflow.py、批准清单与 tools/check_phase0.py 均不修改；新覆盖写独立测试。

拟改文件逐一列出（实现前按实际细化 diff，超出清单先说明）：

| 文件 | 目的 |
|---|---|
| medical_admin/server.py | 响应头统一、Host 边界、预览/下载类型与下载名；保留来源/token |
| medical_admin/attachments.py | SVG 内容与类型判定、文件名辅助函数，复用上传和恢复校验 |
| medical_admin/static/app.js | 集中输出函数及高风险调用链、移除动态 style 属性字符串 |
| medical_admin/static/office.js | 复用集中输出、附件 URL/正文上下文；保持原生顶层预览交互 |
| medical_admin/static/index.html | 若新增同源安全辅助脚本则调整外链脚本加载顺序，无内联脚本 |
| medical_admin/static/security.js（拟新增） | 如确需将 esc 从全局移出则提供集中共享转义/URL 辅助；先核对全局依赖顺序，避免无意义搬家 |
| tests/test_web_security.py（新增） | HTTP 头、Host、SVG/旧附件/下载名覆盖 |
| tests/browser_web_security.py（新增） | 字段 XSS、PDF/图片/TXT 预览、CSP 全交互覆盖 |
| tools/csp_audit.py（新增） | 全站浏览器 securitypolicyviolation 收集，不改锁定测试 |
| tools/run_phase0.py | 接入 CSP 收集/违规闸门；保持既有诊断不掩盖首错 |
| docs/phase1/1A_AUDIT.md、1A_PLAN.md、1A_RESULTS.md（新增） | 审计更新、实施证据与限制 |

不预先承诺 security.js 必须新增；优先保留 app.js:364 现有 esc 并补齐上下文边界。若仅复用原函数足够，删除该可选变更项，避免扩大范围。login.js 当前使用 textContent，无计划修改；CSS 文件无计划修改。

## 提交 1：响应头一致性与 CSP Report-Only 观测

统一 send、login_redirect 与适用协议错误的响应头。保留当前强制 CSP，不把当前防护降为只有 Report-Only；额外增加目标策略的 Content-Security-Policy-Report-Only，并在测试中区分 disposition=enforce/report。

目标头：

- X-Content-Type-Options: nosniff：阻止类型嗅探。
- Referrer-Policy: no-referrer：符合 §6.3，避免从本地页泄露 URL。
- Cache-Control: no-store：保留接口和附件当前行为；静态先保持现状，不引入缓存策略变更。
- Content-Security-Policy-Report-Only：`default-src 'self'; script-src 'self'; style-src 'self'; style-src-attr 'none'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'; img-src 'self' data: blob:; connect-src 'self'; frame-src 'self'`。明确收集报告，不能将未收到网络 report 当作无违规；本地不新增对外报告端点。
- 最终强制 CSP 使用同一目标策略；不加入 script-src unsafe-inline、unsafe-eval 或整站样式 unsafe-inline。
- Set-Cookie 保持 HttpOnly/SameSite=Strict/Path=/ 及正确注销，不为纯 HTTP localhost 盲目强加 Secure；本阶段不修改会话语义。

测试侧在每个浏览器 context 首次导航前注入 securitypolicyviolation 监听并回传 Python 收集器；覆盖新开页面和 PDF/图片/TXT 顶层预览。不能在导航结束后才安装监听。按 sourceFile、line、directive、disposition、blockedURI 记录，可去重展示但必须保留原始次数。现有强策略和目标 Report-Only 违规均记录。

运行完整浏览器套件，列出全部违规；初始允许报告现状，不谎报清零。新增独立头矩阵测试覆盖静态、登录页、API 成功/401/403/404/500、附件下载/预览、303、适用标准库错误方法分支；固定数据合成且不泄露 token。

## 提交 2：Host 边界、附件与下载名

Host 沿用现有两个明确主机名加实际 server.server_port 的白名单；拒绝缺失/重复 Host、逗号/空格/控制字符、userinfo、错误端口、外域和 IPv6 等未授权形式，统一 403。端口 0 测试必须读取绑定后的 server_port，不能将 `localhost:0` 放行。有效 Host 配非本机 Origin 继续 403；保留合法无 Origin 客户端和现有写入 token/原生 _token 流程。测试 POST 原生表单和 JSON、GET 及附件分支。

附件保留 PDF、位图、TXT/CSV、Office、压缩包既有上传白名单，不引入任意扩展；SVG 按扩展名和内容双重拒绝，内容扫描在 base64 解码后进行，覆盖 BOM、空白、XML 声明、大小写、注释及 .png/.txt 等伪装扩展。使用标准库进行受限检查，不解析外部实体、不解压任意归档；位图/PDF/ZIP 等做相应签名一致性验证。TXT 使用严格 UTF-8 解码并拒绝 SVG/HTML 活动文档伪装。明确签名校验只是类型边界，不宣称为杀毒或 Office 宏扫描。对老式 Office/压缩包支持矩阵逐项列测试，不因检查不足而静默剔除原有合法格式。

区分“新写入验证”与“既有文件安全读取”：上传/恢复不得绕过验证，历史不合规文件不删除、不改库、不升级 schema；下载时重新分类，不合规/未知内容强制 `application/octet-stream` + `Content-Disposition: attachment`，即使 view=1 也不能预览。合法预览仅限 PDF、PNG/JPEG/WEBP/GIF、UTF-8 TXT，所有响应 nosniff。恢复含不合规文件时必须明确拒绝并保持原库不变，或经确认采用兼容降级读取；不得静默丢弃附件。

下载名集中净化：处理 /、反斜线、引号、CR/LF、NUL、全部 C0/DEL 控制符，去除路径语义，空名给稳定回退；生成受限 ASCII `filename="..."` 与 RFC 5987 `filename*=UTF-8''...`，百分号编码显式 safe=''。保留中文显示，不能由净化改写数据库原始名称。覆盖附件、报表、备份下载所有入口，并验证头注入载荷。

PDF 策略：沿用 office.js:84 的同源新窗口顶层原生预览，不新增 object/embed，也不先改成 iframe。专门使用结构有效的合成 PDF，在目标 object-src none 下验证实际 Chrome 原生阅读、下载和鉴权；不能用 `%PDF` 字符串或只检查 HTTP 200 代替预览验收。若浏览器原生 PDF 受目标策略限制，先报告证据与替代方案让用户确认；不得放开 object-src、引入在线 viewer 或静默取消预览功能。

## 提交 3：输出上下文与内联样式清理

以审计表 72 个 HTML 写入点逐项过账：

1. 优先 app.js:813 utility、:808 详情、:810 历史、:819 导入、:679/:760 编辑及 office.js:40/:47/:84/:112。审查所有调用者，特别是 editorFields 返回的表单文本/属性。
2. 其次 app.js:35/:77/:129/:212/:213/:271/:279/:284/:292/:488/:594/:604/:826/:829/:860 的目录、搜索、图表和列表链；新增名单、科室名、号码、备注的上下文用例。
3. 普通文本优先 textContent；确需模板时统一 esc，HTML 属性按同一字符集转义；URL 参数独立 encodeURIComponent，不将 HTML 转义当 URL 编码；内部 entity/key/class/ID 使用可验证白名单/约束。常量模板保留，不将任意 HTML 字符串标记为“安全文本”。
4. app.js:193 去掉拼接的 style 属性，改成受限数值的 CSSOM 单属性赋值/同等安全方式，保留 --grade-digits 计算值和现有视觉。:199/:204/:216 的 CSSOM 数值操作分别验证；不得通过追加覆盖 CSS 或 unsafe-inline 消除报告。

例外清单初始为空；唯一动态 style 模板计划移除，无保留理由。若运行时发现新的必须保留的样式，先给出位置、值域、用途与替代评估，再经用户确认；不能将“大量内联样式”作为未统计的笼统例外。

XSS 载荷至少为 `<img src=x onerror="window.__xss=1">`、`"><script>window.__xss=1</script>`、混合单双引号、`</textarea>`、超长字符串。覆盖人员姓名/工号/职务/备注，科室名/别称，楼幢/病区名，通讯录姓名/备注，事项标题/说明/推进备注/负责科室文字，附件原名/备注及搜索、详情、编辑、历史和导入预览。合法自由文本以字面文本显示、__xss 未设置、无 CSP 违规；受枚举/长度/文件名限制的输入必须明确被拒且原子无改动，不伪造绕过字段规则来强求保存。不能只依赖 CSP 阻止脚本而忽略 DOM 注入。

## 提交 4：违规清零后启用目标强制策略

Report-Only 与现有强制违规均清零后，把目标策略提升为强制，并运行完整 run_phase0；清零后仍保留测试侧全站收集。本阶段现有强制 CSP 始终保留，不存在临时全放开窗口。未实现前不得宣称“全站零违规”。

PDF 预览专项、图片/TXT、新窗口、原生登录表单、JS 错误、未保存编辑和恢复等关键交互必须覆盖。静态 UI 不变，用合成样本固定日期、1920/1440/1280/1024 截图检查移除 style 模板后视觉等价；手机不扩大为本阶段阻断范围。

## 每笔验证、风险与回退

每笔先跑新增相关测试和保护检查，再运行 `.venv/Scripts/python.exe -B tools/run_phase0.py`；预期已知差异保持 11，无新增失败/错误/意外通过/登记缺项，退出 0。出现新错误立即停止并报告，即便诊断重跑通过也不继续。运行产物默认只在 tools/.cache/phase0，不使用 --update-baseline 更新基线。

主要风险：CSP 与原生 PDF 插件交互；属性/URL/HTML 混合上下文导致遗漏；更严格签名误拒既有合法 Office 文件；全站监听遗漏新窗口；原生 303/标准库错误头不一致。用上述专项和完整回归逐一验证，未证明的兼容性写明限制，不能以大范围放宽策略兜底。

每笔独立提交，保留前一版本与 diff；本任务 git 授权未包含 revert，若需回退，先申请后用新的反向提交恢复对应源码，不 reset/rebase/amend、不删标签、不动业务数据。所有恢复/导入实验只用临时库；不在正式库试验。

## 审批点

请用户确认本计划及 PDF 不兼容时的停点、附件内容验证/恢复兼容策略，再开始任何 medical_admin 或测试改动。本次仅交付审计与计划，停止于此。

# Phase 1A 实施计划（已批准修订；本轮限提交 1、2）

日期：2026-11-17。依据 MASTER_SPEC_v2.md §6.3、§7 的 1A、§8，以及同目录 1A_AUDIT.md。用户已批准实施，本轮仅授权修订提交、提交 1 与提交 2；提交 2 验证后停止，提交 3、4 需再次确认。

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

统一 send、303 login_redirect 与所有标准库错误分支的 nosniff/CSP；无法覆盖的分支须逐项说明。保留当前强制 CSP，不把当前防护降为只有 Report-Only；额外增加目标策略的 Content-Security-Policy-Report-Only，并在测试中区分 disposition=enforce/report。

目标头：

- X-Content-Type-Options: nosniff：阻止类型嗅探。
- Referrer-Policy: same-origin。Chrome 对 no-referrer 下的同源原生表单 POST 发送 Origin: null，会被来源检查拒绝（实测 403），故保留 same-origin；本应用无外链与外部资源，泄露面与 no-referrer 等价。
- Cache-Control: no-store：保留接口和附件当前行为；静态先保持现状，不引入缓存策略变更。
- Content-Security-Policy-Report-Only：`default-src 'self'; script-src 'self'; style-src 'self'; style-src-attr 'none'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'; img-src 'self' data: blob:; connect-src 'self'; frame-src 'self'`。明确收集报告，不能将未收到网络 report 当作无违规；本地不新增对外报告端点。
- 最终强制 CSP 使用同一目标策略；不加入 script-src unsafe-inline、unsafe-eval 或整站样式 unsafe-inline。
- Set-Cookie 保持 HttpOnly/SameSite=Strict/Path=/ 及正确注销，不为纯 HTTP localhost 盲目强加 Secure；本阶段不修改会话语义。

测试侧在每个浏览器 context 首次导航前注入 securitypolicyviolation 监听并回传 Python 收集器；覆盖新开页面和 PDF/图片/TXT 顶层预览。不能在导航结束后才安装监听。按 sourceFile、line、directive、disposition、blockedURI 记录，可去重展示但必须保留原始次数。现有强策略和目标 Report-Only 违规均记录。

运行完整浏览器套件，列出全部违规；初始允许报告现状，不谎报清零。新增独立头矩阵测试覆盖静态、登录页、API 成功/401/403/404/500、附件下载/预览、303、适用标准库错误方法分支；固定数据合成且不泄露 token。

## 提交 2：Host 边界、附件与下载名

Host 沿用现有两个明确主机名加实际 server.server_port 的白名单；拒绝缺失/重复 Host、逗号/空格/控制字符、userinfo、错误端口、外域和 IPv6 等未授权形式，统一 403。端口 0 测试必须读取绑定后的 server_port，不能将 `localhost:0` 放行。有效 Host 配非本机 Origin 继续 403；保留合法无 Origin 客户端和现有写入 token/原生 _token 流程。测试 POST 原生表单和 JSON、GET 及附件分支。

附件保留既有扩展白名单；SVG 扩展名及明显 SVG/HTML/脚本文本内容双重拒绝，覆盖 BOM、空白、XML 声明、大小写、注释变体。TXT/CSV 不强制 UTF-8：GBK 等编码可上传下载；只有严格 UTF-8 解码成功的合法 TXT 才内联预览，CSV 保持下载。

仅预览类型要求正向签名：PDF 的 %PDF- 出现在前 1024 字节内；PNG/JPEG/WEBP/GIF 签名一致。Office/ZIP/7Z/RAR 不要求正向签名，仅拒绝明显活动文本伪装。测试使用真实形态最小 docx/xlsx、旧 doc/xls/ppt（OLE 头）、空 ZIP、GBK TXT/CSV、少量前置字节的有效 PDF；发现合法格式误拒立即停止报告。

恢复采用兼容降级读取：新上传执行新校验；恢复不因新增内容、签名或文件名规则拒绝历史附件。保留原有完整性/关联校验，不改库、不升级 schema、不清洗历史名称或内容；含历史不合规附件的备份必须可恢复，原始字节和 SHA-256 一致。每次读取重新分类，不合规/未知文件强制 application/octet-stream + attachment，即使 view=1 也不可预览。补充真实 HTTP 恢复及字节一致性测试。

下载名集中净化：处理 /、反斜线、引号、CR/LF、NUL、全部 C0/DEL 控制符，去除路径语义，空名给稳定回退；生成受限 ASCII `filename="..."` 与 RFC 5987 `filename*=UTF-8''...`，百分号编码显式 safe=''。保留中文显示，不能由净化改写数据库原始名称。覆盖附件、报表、备份下载所有入口，并验证头注入载荷。

PDF 策略：沿用 office.js:84 的同源新窗口顶层原生预览，不新增 object/embed，也不先改成 iframe。专门使用结构有效的合成 PDF，在目标 object-src none 下验证实际 Chrome 原生阅读、下载和鉴权；不能用 `%PDF` 字符串或只检查 HTTP 200 代替预览验收。用户预批退路：如真实 Chrome 原生 PDF 在目标 object-src none 下不可用，仅 view=1 的合法 PDF 响应允许专用窄 CSP，去掉 object-src none 而保留其他指令；页面响应保持目标策略。不引入在线 viewer，不取消预览。必须用结构有效的合成 PDF 验证真实预览、下载和未登录鉴权并附证据。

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

## 已批准节奏与停止点

修订先作为 `docs: amend phase1A plan` 单独提交。随后提交 1、提交 2；每笔提交（含修订提交）后完整运行 run_phase0。预期失败 0、已知差异 11、意外通过 0、退出码 0；任何新错误立即停止，即便诊断重跑通过也不继续。

提交 2 后汇报 diff 摘要、逐文件业务源码说明、完整基线、Referrer-Policy 实测、PDF 预览实测、附件格式矩阵、git status、git log -8，然后停止等待用户确认。提交 3、4 尚未授权开工。上述用户修订优先于原计划文字；不得自行更新 Spec。

已确认：提交 3 清理 app.js:193 被现有强制 CSP 拦截的 style 属性后，按职称按钮数字宽度核对视觉；不要求与旧基线逐像素一致，记录实际差异。

## 提交 2 最新执行修订（2026-11-17）

- 拆为 2a `security(phase1A): enforce host boundary and safe download names` 与 2b `security(phase1A): validate attachment content and degrade legacy files`。共享 server.py、test_web_security.py 按职责暂存：2a 仅 Host/Origin 与下载名；2b 为附件读取、CSP 测试构造参数及附件测试。只 add 明确路径，不 add -A。
- Server 增加仅构造参数 csp_mode（observe/enforce）；默认旧策略强制、目标 Report-Only，无环境变量或 CLI 开关。提交 4 切换默认后，若测试不再需要即删除该参数。
- 新增 tests/security_headers.py 集中调用 Playwright all_headers；HTML、PDF 和鉴权头读取复用。Python 头矩阵继续 http.client。H3 已确认，不启用窄 CSP；只有真实目标策略渲染失败才按预批退路处理。
- PDF 使用 Python 限时轮询、函数形式 evaluate 读取状态；不在查看器执行字符串求值。验证扩展帧、可见工具栏、页码、正文截图像素；同一服务/PDF 对照 observe。截图与 SHA-256 证据保存 tools/.cache/phase0，不更新基线。
- CSP 原始记录和归并表每次写 UTC 时间戳新文件，保留文档 URL 和来源帧。chrome-extension 查看器内部事件单独归类、不计应用闸门；同源 PDF 文档仍计入。当前仍是观测阶段，不宣称应用零违规。
- 按最新授权每笔提交前跑相关新增测试，2b 后跑完整 run_phase0。仅新增测试/工具的技术错误可修复继续并留记录；既有测试、真实行为/安全缺陷仍立即停止。提交 2b 完成后停止，3/4 尚未授权。

## 本轮批准的分类规则与提交 3 节奏

上传、恢复和读取共用 classify_attachment。图片按签名；PDF 标记在前 1024 字节且前缀无 `<`；Office/压缩格式去 BOM/空白后不得以 `<` 开头。TXT/CSV 拒绝开头 ASCII 标签形态，前 256KiB 中间活动标签只降级下载；预览仍要求严格 UTF-8。检测副本处理 UTF-16 BOM 和 NUL 间隔，不修改原始字节。名称禁止路径分隔符、全部 C0/DEL，允许双引号；存量违规名称只降级读取，恢复不受新增安全规则拒绝。

2a 包含 Host/下载名/CSP 构造参数、完整响应头辅助函数与计划；2b 包含统一附件分类、读取接线、附件/PDF测试和 CSP 分类工具。共享文件使用暂存职责片段，完整未提交版本先保存在 tools/.cache/phase0，再恢复工作副本；不使用 add -A。2a 前运行对应测试；2b 后完整闸门成功且无格式误拒，再执行原计划提交 3。提交 3 保留 1920/1440/1280/1024 职称按钮前后截图并按数字宽度检查，完成即停止；提交 4 仍需确认。

提交 3 实际文件补充：tests/browser_output_security.py（独立输出上下文/四档宽度验收）、tools/capture_phase1_grade.py（固定合成排版前后截图，仅缓存输出）。保留 app.js 中现有集中 esc；office.js 审查后无需修改，security.js 不新增。Phase1 工具范围相应包含已批准的 app.js/office.js，冻结检查及批准清单不改。

## 提交 4 最新批准与执行范围

用户已验收 2a、2b、提交 3 并授权提交 4。默认仅发送目标强制 CSP，删除旧策略、Report-Only 和不再需要的 Server csp_mode 构造参数；PDF 无窄策略例外。删除观察模式专用对照，保留默认强制下的头、渲染、下载与 401 断言。

新增 tests/browser_csp_tour.py，在每个 context 首次导航前监听，覆盖复用既有交互测试及新增路由、CRUD、恢复、新窗口顶层 PDF/图片/TXT；应用文档（包含同源 PDF）违规计入退出码，查看器内部帧独立记录。新增 tests/test_csp_audit.py 自检分类与门禁。所有证据使用缓存 UTC 时间戳文件。XSS 逐字段/位置证据和 72 写入点过账写入 RESULTS，未覆盖格明确标注，不把抽样通过写成全覆盖。完成提交 4 后运行全量，出现真实失败即停止；不进入 1B。

最新批准补充：图片/纯文本浏览器内置文档样式按严格六条件分类，保留原始事件与单独计数；HTML/PDF和脚本违规不能排除。截图阶段接入同一分类并影响退出码，smoke明确不在零违规口径。例外在Phase 3应用内附件查看后重新评估删除。XSS边界显示与超长拒绝分列，所有缺项标原因；详见RESULTS。提交4允许拆为默认强制与巡检/分类两笔。

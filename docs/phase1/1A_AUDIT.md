# Phase 1A Web 安全只读盘点

日期：2026-11-17。盘点基点：d0684b2。仅检查源码和临时合成资料；没有读取真实数据库、密码配置、备份或附件。本文记录现状与缺口，不代表已加固或已完成 XSS 验收。

## 1. 基线与证据范围

本次 `.venv/Scripts/python.exe -B tools/run_phase0.py`：后端 113 项（111 通过、2 预期失败），浏览器 150 项（141 通过、1 登记内 B03 失败、8 预期失败）；Node、smoke 均退出 0；40 张截图；汇总失败 0、已知差异 11、意外通过 0、缺项 0、总退出码 0。诊断报告无未登记失败，未重跑。

补充检查：HTMLParser 检查两个静态 HTML；扫描五个 JS 中 HTML 写入和模板属性；临时 SQLite＋127.0.0.1 随机端口实测 HTTP；固定日期合成样本、Chrome 1440 视口采集 10 个路由的 securitypolicyviolation。原始采样默认缓存于 tools/.cache/phase0/1A-header-samples.json、1A-csp-samples.json，不更新 docs/phase0 基线。

## 2. HTTP 响应头与入口

统一发送器 `medical_admin/server.py:43-57` 对静态 HTML/CSS/JS、JSON API、附件及经 send 返回的 4xx/5xx 设置：

| 头 | 当前值 |
|---|---|
| Content-Type | JSON 默认 application/json; charset=utf-8；静态按扩展名；附件取数据库 mime |
| Content-Length | 实际响应字节数 |
| Cache-Control | no-store |
| X-Content-Type-Options | nosniff |
| Referrer-Policy | same-origin（规范要求 no-referrer） |
| Content-Security-Policy | default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; frame-ancestors 'none'; base-uri 'none' |
| Content-Disposition | 下载时 attachment; filename*=UTF-8''加百分号编码名称；预览不设置 |
| Set-Cookie | 适用登录/注销响应：HttpOnly; SameSite=Strict; Path=/；注销 send 路径另有 Max-Age=0 |
| Server / Date | BaseHTTPRequestHandler 自动添加；本次 Server 为 BaseHTTP/0.6 Python/3.11.9 |

实测 `/`、`/style.css`、`/api/health`、已登录 `/api/bootstrap`、未登录 bootstrap 的 401、附件下载/预览、非法 Host/Origin 的 403 均走统一头。

例外：`server.py:61-70` 原生表单 303 重定向仅有 Server/Date、Location、Content-Length: 0、Cache-Control: no-store、Referrer-Policy: same-origin，适用时 Set-Cookie；缺 nosniff 和 CSP。实测错误密码 303 符合此分支。未实现的方法与协议解析错误由标准库处理，未走 send，不能声称所有协议错误均已统一覆盖。

当前 CSP 已经强制执行；缺 object-src 'none'、form-action 'self'、img-src blob:；没有 Report-Only。默认源规则不能等同于明确 object-src 'none'。不应把现状写成“完全没有 CSP”。

## 3. Host、来源、写入 token

`server.py:102-109` 的 allowed 已校验 Host 严格等于 `127.0.0.1:{server_port}` 或 `localhost:{server_port}`。GET:111、POST:197 都先调用；端口 0 由系统绑定后使用实际 server_port，因此无需接受文字端口 0。非法 Host 和非本机 Origin 实测 403。缺失 Origin 允许；未读 Referer；不接受 IPv6、其他主机名或大小写变体。

POST `server.py:200-213`：公开认证 API 使用 login_token，其他写入使用 X-App-Token 与 server.token，并校验登录；原生表单 `server.py:71-93` 校验 _token，使用 compare_digest。`server.py:213-216` 读取请求体后再次检查登录。现有逻辑应保留，不应重复实现为第二套规则。

## 4. CSP 静态计数与动态位置

统计范围：medical_admin/static/index.html、login.html 和同目录五个 JS（含 pinyin-pro.js）。不把 JS 中 `.onclick = function` 算作 HTML 内联事件属性。

| 项目 | 静态 HTML | JS 生成 HTML 模板 |
|---|---:|---:|
| 内联 script（无 src） | 0 | 0（未见生成 script 模板） |
| on* 事件属性 | 0 | 0 |
| style 属性 | 0 | 1 处源码模板 |

外链脚本共 5 个：index.html:11 为 /pinyin-pro.js、/search.js、/office.js、/app.js；login.html:21 为 /login.js。不存在内联 script 的位置清单为空。

唯一模板 style：`app.js:193` 职称按钮 `style="--grade-digits:${String(grades[g]).length}"`，一次模板可生成多个元素，源码次数不能等同运行时元素数。

另有 CSSOM 样式写入 3 处：`app.js:199` 和 `204` 设置 gridTemplateColumns，`216` 设置受 0–100 限制的 width；与 HTML style 属性区分登记，没有据此放开 unsafe-inline。

Chrome 路由采样：登录 0、首页 10 次 style-src-attr/enforce/inline 事件（触发位置 app.js:292，构造来源为 :193）；office/home、office/collections、office/calendar、departments、beds、rotations、contacts、data/exchange 各 0。首页多次渲染可重复计数。该采样并非完整交互 CSP 回归，也不是新增测试闸门错误；现有全量测试没有对所有 CSP 事件作零违规断言。

## 5. HTML 拼接、集中转义与边界

存在集中函数 `app.js:364` 的 esc，转义 &、<、>、双引号、单引号。office.js 使用同一全局 esc；`office.js:15` options 同时转义 option 值和标签。`app.js:410` 附近的 ref、badge、empty 等函数输出转义文本；login.js:17-31 使用 textContent。search.js、login.js、pinyin-pro.js 未发现下述 HTML 写入操作。

全量源码调用点：app.js 62 个，office.js 10 个，共 72 个；outerHTML 赋值 0。它们不是 72 个已确认 XSS 漏洞，也不能因存在 esc 就判定全部安全。下表区分常量/清空与业务数据入口；“业务/用户”包括辅助函数返回 HTML，必须追踪调用链。

| 文件与行 | 操作 | 内容来源及审查重点 |
|---|---|---|
| medical_admin/static/app.js:35 | innerHTML | 包含业务/用户数据或其 HTML 辅助函数；逐项追踪 esc、属性/URL 上下文和数值约束 |
| medical_admin/static/app.js:77 | innerHTML | 包含业务/用户数据或其 HTML 辅助函数；逐项追踪 esc、属性/URL 上下文和数值约束 |
| medical_admin/static/app.js:79 | innerHTML | 固定模板/清空或受限枚举、日期、内部 ID；不得接受任意 HTML 参数 |
| medical_admin/static/app.js:124 | innerHTML | 固定模板/清空或受限枚举、日期、内部 ID；不得接受任意 HTML 参数 |
| medical_admin/static/app.js:129 | innerHTML | 包含业务/用户数据或其 HTML 辅助函数；逐项追踪 esc、属性/URL 上下文和数值约束 |
| medical_admin/static/app.js:209 | innerHTML | 固定模板/清空或受限枚举、日期、内部 ID；不得接受任意 HTML 参数 |
| medical_admin/static/app.js:212 | innerHTML | 包含业务/用户数据或其 HTML 辅助函数；逐项追踪 esc、属性/URL 上下文和数值约束 |
| medical_admin/static/app.js:213 | innerHTML | 包含业务/用户数据或其 HTML 辅助函数；逐项追踪 esc、属性/URL 上下文和数值约束 |
| medical_admin/static/app.js:225 | innerHTML | 快速联系弹窗模板与搜索控件辅助函数；用户查询文本须追踪 esc |
| medical_admin/static/app.js:271 | innerHTML | 包含业务/用户数据或其 HTML 辅助函数；逐项追踪 esc、属性/URL 上下文和数值约束 |
| medical_admin/static/app.js:278 | innerHTML | 固定模板/清空或受限枚举、日期、内部 ID；不得接受任意 HTML 参数 |
| medical_admin/static/app.js:279 | innerHTML | 包含业务/用户数据或其 HTML 辅助函数；逐项追踪 esc、属性/URL 上下文和数值约束 |
| medical_admin/static/app.js:284 | innerHTML | 包含业务/用户数据或其 HTML 辅助函数；逐项追踪 esc、属性/URL 上下文和数值约束 |
| medical_admin/static/app.js:290 | innerHTML | 固定模板/清空或受限枚举、日期、内部 ID；不得接受任意 HTML 参数 |
| medical_admin/static/app.js:292 | innerHTML | 包含业务/用户数据或其 HTML 辅助函数；逐项追踪 esc、属性/URL 上下文和数值约束 |
| medical_admin/static/app.js:315 | innerHTML | 包含业务/用户数据或其 HTML 辅助函数；逐项追踪 esc、属性/URL 上下文和数值约束 |
| medical_admin/static/app.js:329 | innerHTML | 包含业务/用户数据或其 HTML 辅助函数；逐项追踪 esc、属性/URL 上下文和数值约束 |
| medical_admin/static/app.js:355 | innerHTML | 包含业务/用户数据或其 HTML 辅助函数；逐项追踪 esc、属性/URL 上下文和数值约束 |
| medical_admin/static/app.js:435 | innerHTML | 固定模板/清空或受限枚举、日期、内部 ID；不得接受任意 HTML 参数 |
| medical_admin/static/app.js:441 | innerHTML | 固定模板/清空或受限枚举、日期、内部 ID；不得接受任意 HTML 参数 |
| medical_admin/static/app.js:488 | innerHTML | 包含业务/用户数据或其 HTML 辅助函数；逐项追踪 esc、属性/URL 上下文和数值约束 |
| medical_admin/static/app.js:558 | insertAdjacentHTML | 固定模板/清空或受限枚举、日期、内部 ID；不得接受任意 HTML 参数 |
| medical_admin/static/app.js:560 | insertAdjacentHTML | 固定模板/清空或受限枚举、日期、内部 ID；不得接受任意 HTML 参数 |
| medical_admin/static/app.js:563 | insertAdjacentHTML | 固定模板/清空或受限枚举、日期、内部 ID；不得接受任意 HTML 参数 |
| medical_admin/static/app.js:573 | insertAdjacentHTML | 包含业务/用户数据或其 HTML 辅助函数；逐项追踪 esc、属性/URL 上下文和数值约束 |
| medical_admin/static/app.js:575 | insertAdjacentHTML | 固定模板/清空或受限枚举、日期、内部 ID；不得接受任意 HTML 参数 |
| medical_admin/static/app.js:577 | insertAdjacentHTML | 固定模板/清空或受限枚举、日期、内部 ID；不得接受任意 HTML 参数 |
| medical_admin/static/app.js:583 | innerHTML | 固定模板/清空或受限枚举、日期、内部 ID；不得接受任意 HTML 参数 |
| medical_admin/static/app.js:584 | innerHTML | 包含业务/用户数据或其 HTML 辅助函数；逐项追踪 esc、属性/URL 上下文和数值约束 |
| medical_admin/static/app.js:586 | innerHTML | 固定模板/清空或受限枚举、日期、内部 ID；不得接受任意 HTML 参数 |
| medical_admin/static/app.js:587 | innerHTML | 固定模板/清空或受限枚举、日期、内部 ID；不得接受任意 HTML 参数 |
| medical_admin/static/app.js:589 | insertAdjacentHTML | 固定模板/清空或受限枚举、日期、内部 ID；不得接受任意 HTML 参数 |
| medical_admin/static/app.js:591 | insertAdjacentHTML | 固定模板/清空或受限枚举、日期、内部 ID；不得接受任意 HTML 参数 |
| medical_admin/static/app.js:592 | innerHTML | 固定模板/清空或受限枚举、日期、内部 ID；不得接受任意 HTML 参数 |
| medical_admin/static/app.js:594 | innerHTML | 包含业务/用户数据或其 HTML 辅助函数；逐项追踪 esc、属性/URL 上下文和数值约束 |
| medical_admin/static/app.js:595 | insertAdjacentHTML | 包含业务/用户数据或其 HTML 辅助函数；逐项追踪 esc、属性/URL 上下文和数值约束 |
| medical_admin/static/app.js:596 | insertAdjacentHTML | 固定模板/清空或受限枚举、日期、内部 ID；不得接受任意 HTML 参数 |
| medical_admin/static/app.js:602 | innerHTML | 固定模板/清空或受限枚举、日期、内部 ID；不得接受任意 HTML 参数 |
| medical_admin/static/app.js:603 | innerHTML | 固定模板/清空或受限枚举、日期、内部 ID；不得接受任意 HTML 参数 |
| medical_admin/static/app.js:604 | innerHTML | 包含业务/用户数据或其 HTML 辅助函数；逐项追踪 esc、属性/URL 上下文和数值约束 |
| medical_admin/static/app.js:660 | insertAdjacentHTML | 固定模板/清空或受限枚举、日期、内部 ID；不得接受任意 HTML 参数 |
| medical_admin/static/app.js:664 | innerHTML | 固定模板/清空或受限枚举、日期、内部 ID；不得接受任意 HTML 参数 |
| medical_admin/static/app.js:679 | innerHTML | 包含业务/用户数据或其 HTML 辅助函数；逐项追踪 esc、属性/URL 上下文和数值约束 |
| medical_admin/static/app.js:684 | innerHTML | 固定模板/清空或受限枚举、日期、内部 ID；不得接受任意 HTML 参数 |
| medical_admin/static/app.js:688 | insertAdjacentHTML | 固定模板/清空或受限枚举、日期、内部 ID；不得接受任意 HTML 参数 |
| medical_admin/static/app.js:689 | insertAdjacentHTML | 固定模板/清空或受限枚举、日期、内部 ID；不得接受任意 HTML 参数 |
| medical_admin/static/app.js:690 | insertAdjacentHTML | 固定模板/清空或受限枚举、日期、内部 ID；不得接受任意 HTML 参数 |
| medical_admin/static/app.js:699 | insertAdjacentHTML | 包含业务/用户数据或其 HTML 辅助函数；逐项追踪 esc、属性/URL 上下文和数值约束 |
| medical_admin/static/app.js:719 | innerHTML | 固定模板/清空或受限枚举、日期、内部 ID；不得接受任意 HTML 参数 |
| medical_admin/static/app.js:737 | innerHTML | 固定模板/清空或受限枚举、日期、内部 ID；不得接受任意 HTML 参数 |
| medical_admin/static/app.js:760 | innerHTML | 包含业务/用户数据或其 HTML 辅助函数；逐项追踪 esc、属性/URL 上下文和数值约束 |
| medical_admin/static/app.js:800 | insertAdjacentHTML | 固定模板/清空或受限枚举、日期、内部 ID；不得接受任意 HTML 参数 |
| medical_admin/static/app.js:808 | innerHTML | 详情 html 聚合字段/引用/联系人/历史入口；需追踪整条构造链 |
| medical_admin/static/app.js:810 | innerHTML | 历史 payload/原因经 esc；effective、seq、batch 等直接插值，需核对受信约束并补测试 |
| medical_admin/static/app.js:813 | innerHTML | utility 接收任意已组装 HTML；标题 textContent，正文安全依赖所有调用者 |
| medical_admin/static/app.js:819 | innerHTML | 包含业务/用户数据或其 HTML 辅助函数；逐项追踪 esc、属性/URL 上下文和数值约束 |
| medical_admin/static/app.js:826 | innerHTML | 包含业务/用户数据或其 HTML 辅助函数；逐项追踪 esc、属性/URL 上下文和数值约束 |
| medical_admin/static/app.js:826 | innerHTML | 包含业务/用户数据或其 HTML 辅助函数；逐项追踪 esc、属性/URL 上下文和数值约束 |
| medical_admin/static/app.js:829 | innerHTML | 包含业务/用户数据或其 HTML 辅助函数；逐项追踪 esc、属性/URL 上下文和数值约束 |
| medical_admin/static/app.js:860 | innerHTML | 包含业务/用户数据或其 HTML 辅助函数；逐项追踪 esc、属性/URL 上下文和数值约束 |
| medical_admin/static/app.js:881 | innerHTML | 固定模板/清空或受限枚举、日期、内部 ID；不得接受任意 HTML 参数 |
| medical_admin/static/app.js:902 | innerHTML | 包含业务/用户数据或其 HTML 辅助函数；逐项追踪 esc、属性/URL 上下文和数值约束 |
| medical_admin/static/office.js:22 | innerHTML | 固定模板/清空或受限枚举、日期、内部 ID；不得接受任意 HTML 参数 |
| medical_admin/static/office.js:23 | innerHTML | 固定模板/清空或受限枚举、日期、内部 ID；不得接受任意 HTML 参数 |
| medical_admin/static/office.js:24 | innerHTML | 包含业务/用户数据或其 HTML 辅助函数；逐项追踪 esc、属性/URL 上下文和数值约束 |
| medical_admin/static/office.js:34 | innerHTML | 包含业务/用户数据或其 HTML 辅助函数；逐项追踪 esc、属性/URL 上下文和数值约束 |
| medical_admin/static/office.js:40 | innerHTML | 事项标题/说明/经办人/科室/推进备注等经 esc；动态属性仍需 XSS 回归 |
| medical_admin/static/office.js:47 | innerHTML | 包含业务/用户数据或其 HTML 辅助函数；逐项追踪 esc、属性/URL 上下文和数值约束 |
| medical_admin/static/office.js:53 | innerHTML | 包含业务/用户数据或其 HTML 辅助函数；逐项追踪 esc、属性/URL 上下文和数值约束 |
| medical_admin/static/office.js:56 | innerHTML | 包含业务/用户数据或其 HTML 辅助函数；逐项追踪 esc、属性/URL 上下文和数值约束 |
| medical_admin/static/office.js:84 | innerHTML | 附件名/备注/日期经 esc，URL ID 经 encodeURIComponent；大小为数值 |
| medical_admin/static/office.js:112 | innerHTML | 包含业务/用户数据或其 HTML 辅助函数；逐项追踪 esc、属性/URL 上下文和数值约束 |

优先数据流清单：科室目录与详情（app.js:21、35、264、271、279、808）；快速联系/搜索（:67、77、129）；首页图表/选择/卡片（:145、158、193、212、213、292）；人员与安排列表（:488、594、604）；编辑字段/差异（:617、679、760）；历史（:810）、导入预览（:819）、utility 通用正文（:813）；办公事项、催收、日历、库、附件、迁入预览（office.js:34、40、47、53、56、84、112）。编辑/附件等也通过 utility 间接写入，不能只审计直接含 innerHTML 的行。

覆盖尚未证明完整：schema 标签、日期、内部 ID、历史 seq/batch、CSS 类/数据属性和辅助函数 HTML 有直接插值；应区分后端受限字段与用户文本，不把所有插值一概判为可利用，也不把混合上下文当成已通过 XSS 验收。没有完成全部字段的载荷回归。

## 6. 附件类型、预览和下载名

`attachments.py:11` TYPES 为扩展名→服务端 MIME 白名单：PDF、PNG/JPG/JPEG/WEBP/GIF、TXT/CSV、DOC/DOCX/XLS/XLSX/PPT/PPTX、ZIP/7Z/RAR；没有 SVG。`attachments.py:26-30` 检查扩展名、metadata MIME 一致、内容类型 bytes、大小 ≤10MiB、长度及 SHA-256；`change:50-53` 根据文件名自行生成 MIME，上传请求的 MIME 不是内容真实性证明。没有文件头、解码后内容或 SVG XML 检测。

合成验证：blocked.svg 被拒绝；内容为 SVG XML 的 disguised.png 被接受，HTTP 返回 image/png，说明内容级拒绝尚未实现。nosniff 不等同于上传内容验证；本次未证明该伪装可执行脚本。

`server.py:121-125`：view=1 且存储 MIME 属于 PDF、PNG/JPEG/WEBP/GIF、UTF-8 TXT 时不设 Content-Disposition，其他请求 attachment。下载仍直接信任存储 MIME，未将所有既有不合规内容统一降级为 application/octet-stream。

`office.js:84` 使用 target=_blank、rel=noopener 的同源链接打开预览；PDF 是浏览器原生顶层 PDF 查看，图片和 TXT 同样顶层打开，没有 iframe/object/embed 的自定义预览，也没有用 Blob 加载附件预览。`office.js:18` 的 Blob 是文本导出下载，不是附件预览。严格 object-src none 后原生 PDF 的可用性必须实测，不能由现有下载测试推定。

文件名 `attachments.py:26`：1–180 字，拒绝 /、反斜线、CR、LF、NUL。双引号和其他 C0/DEL 控制字符未全量拒绝。`server.py:52` 使用 urllib.parse.quote 生成 filename*，已编码引号和 CR/LF，不能声称当前直接原样拼头；但 quote 默认 safe='/'，也无统一下载名净化或 ASCII filename 回退。其它下载使用备份名、schema 标签和日期；备份路径另由 server.py:143-146 的 basename/后缀校验约束。

## 7. 现有测试及缺口

- tests/test_http.py:45、52、62：原生登录/CSRF/初始化；:74 Host、Origin、token 拒绝；:156 未登录读写、:179 注销/token；:88 无效备份不覆盖。
- tests/test_auth.py:18、34、49、60：密码哈希、空闲/绝对时限、限流、改密撤销会话。
- tests/test_attachments.py:14、25、36：附件版本/备份、无效扩展/路径/空文件/base64、revision 冲突、原子性；没有专门 SVG 内容伪装测试。
- tests/test_attachment_http.py:10：鉴权下载与恢复字节；:23 大文件流式恢复。tests/browser_attachments.py:20、38：上传/下载/删除及失败保留。
- tests/browser_login_design.py:17、28、36：登录交互与界面；不是完整响应头或 XSS 回归。

缺少统一响应头矩阵、全部 Host 格式边界、SVG 内容/伪装/旧附件降级、所有用户字段 XSS、全站 securitypolicyviolation 零违规、强策略下真实 PDF 原生预览专项验收。本次只读验证补证，不改已有测试。

## 8. 盘点结论与实施边界

已有 Host/来源/token、集中 esc、扩展名白名单、强制 CSP 和 nosniff；优先补响应头分支一致性、目标策略差异与现存 style-src-attr 违规、SVG 内容识别及旧文件降级、下载名统一、混合 HTML 上下文和 XSS 覆盖。此次只写审计与计划，尚未改业务、字段、公式、数据库结构或视觉。实施见 1A_PLAN.md，须用户确认。

## 提交 3 输出上下文复核（原表行号为实施前位置）

原 72 个写入点按其调用链归并复核，静态 HTML 辅助函数继续存在，utility 仍只接收代码中构造的 HTML，未引入任意用户 HTML 接口：

| 原调用点分组 | 边界与本轮处置 |
|---|---|
| app 35/77/129/212/213/271/279/284/292/315/329/355 | 搜索、联系人、目录、图表：自由文本经 esc；计数来自数值计算，枚举类名来自固定表；193 的 style 改为 CSSOM 数值赋值 |
| app 488/549/594/604/608/771/775/804/806 | 人员/安排/详情：补齐 ID、科室/病区引用属性转义，显示字段继续 esc |
| app 617/679/760 及 fieldInput/editorFields 调用链 | 字段值/文本域继续 esc；schema key/type/label 为服务端固定定义，不是自由文本；载荷经真实保存再进入编辑验证 |
| app 808/810/813/814 | 详情/历史/utility/选项：ID/batch/seq 属性 esc，历史请求参数编码；utility 标题 textContent，正文调用者必须已组装安全模板 |
| app 819/826/828/829/830/860/902 | 导入预览/管理/批量/汇总：自由文本原有 esc；补齐设置/目标人员/病区科室属性；日期为后端 ISO 校验，统计为数值，实体/操作来自固定映射 |
| app 79/124/209/225/278/290/435/441/558/560/563/573/575/577/583/584/586/587/589/591/592/595/596/602/603/660/664/684/688/689/690/699/719/737/800/881 | 清空/固定模板、枚举/受限数值及已转义辅助函数；不加入任意 HTML 信任例外 |
| office 22/23/24/34/40/47/53/56/84/112 与 editor 调用链 | 用户标题、说明、备注、名称、表单和迁入字段经 esc；附件 URL 参数 encodeURIComponent；常量图标/类名和数值保持，复用现有集中函数 |

动态选择器引用 ID 的展开/负责人路径使用 CSS.escape。没有借助 CSP 掩盖转义缺失；专项同时断言无注入节点/事件属性和无 CSP 违规。完整应用零违规仍以提交后全量观测为证据，默认策略切换留给提交 4。

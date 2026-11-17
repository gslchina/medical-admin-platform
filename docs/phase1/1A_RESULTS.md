# Phase 1A 分步实施记录

## 已批准修订与提交 1

修订提交：6b54e2d；提交后完整 run_phase0 退出 0，失败 0、已知差异 11、意外通过 0、缺项 0。

Chrome 157.0.8103.52、临时合成服务真实请求实测：响应使用 no-referrer 时，原生 `/auth/login` POST 的 Origin 为 null，返回 403；JSON `/api/auth/login` POST 的 Origin 为 http://127.0.0.1:实际端口，返回 200。按用户修订保留 same-origin，不接受 Origin:null，不修改 Spec。原始证据默认 tools/.cache/phase0/1A-origin-no-referrer.json；新增真实 Chrome 测试固定两种策略的请求头及响应。

响应头通过 Handler.end_headers 统一，覆盖普通 API/静态、原生 303、BaseHTTPRequestHandler.send_error（如 HEAD/DELETE 501、HTTP/1.x 解析错误）。为覆盖早期协议解析错误，send_error 将尚未解析到版本的 HTTP/0.9 默认状态转为 HTTP/1.0 错误响应，再统一补头；已实测 400/414/431/501/505 与应用 500。合法历史 HTTP/0.9 的成功响应本身无头，不属于现代浏览器使用的 HTTP/1.x 页面响应，也不宣称其有响应头保护。连接在构造响应前已断开或底层无法写入时也不能保证头已送达，不通过吞掉异常伪造成功。

保留原强制 CSP，附加更严格的 Report-Only；tools/csp_audit.py 在 context 首次导航前注入监听，收集 directive/disposition/source/line/blockedURI，写入缓存 CSP_AUDIT.json。此时只观测，不把已有 style-src-attr 违规当作提交 4 的清零结果。

冻结 check_phase0.py 明确禁止所有业务 diff，与本阶段已批准源码修改冲突。因此 run_phase0 的完整运行明确使用 phase1_protection，报告 mode=phase1A-approved-source-scope 和实际 businessDiff；仅允许 server.py、attachments.py，保留受锁测试原始 SHA-256、批准清单一致性/暂存区、隐私忽略/追踪与 40 张截图基线校验。旧检查文件和批准清单另以 6aef540 作冻结参照并检查暂存区；没有改动它们或伪报 businessDiff 为空。超范围业务文件直接失败。提交 3、4 尚未开工。

定向响应头测试先复现缺失 Report-Only、303/标准库错误缺失 nosniff，再实现并通过；这属于新增覆盖的实施前红灯，不是全量运行出现的新回归。

提交 1 定向验证：3 项 HTTP 安全测试通过，1 项真实 Chrome Origin 对照通过；Phase 1 保护核验通过，模拟 medical_admin/db.py 越界被拒。CSP 观测为已有 style-src-attr 事件，尚未执行提交 3 的清理或提交 4 的强制升级。

## 提交 2a / 2b 本轮证据（2026-11-17）

2a：0839910；Host/下载名/CSP 参数专项 5 项通过。共享 server.py 和 test_web_security.py 将完整内容保存在忽略缓存后，暂存仅对应职责内容，提交后恢复完整工作副本；未使用 add -A。

2b 提交前：11 项 HTTP/附件安全测试通过，3 项 Chrome 测试通过。84 个绕过组合（12 家族 × png/txt/csv/doc/docx/zip/pdf）全部拒绝。格式矩阵 16 个样本、15 种扩展名：docx/xlsx/doc/xls/ppt/zip/7z/rar/txt/csv/jpg/webp/pdf/png/gif；PDF 两个样本。JPEG 为标准库构造基线灰度编码，WEBP 为标准库拼装 RIFF/VP8；真实 Chrome 各解码为 1×1。OLE 与 7z/rar 是头部形态样本，不声称是完整办公文档/档案编辑器兼容测试。

合法普通 `<草稿>` 文本、GBK CSV/TXT 和带双引号名称接受；文本中段活动标签只下载；C0/DEL/路径名拒绝；PDF 前缀含 `<` 拒绝。历史 SVG 以及合法 PDF 配非法路径/C0/DEL 名称可经 HTTP 备份恢复，数据库原名、内容和 SHA-256 不变，读取均 octet-stream+attachment。

PDF 强制与观察模式分别检查 HTML/PDF 完整 all_headers、扩展帧、工具栏、1 / 1 页码、合成正文（两者深色像素 1191）、下载字节与 SHA-256；未登录两种模式分别 401，并核对对应完整 CSP。未启用窄 CSP。证据为缓存 pdf-enforce.png、pdf-observe.png、pdf-evidence.json、pdf-auth-evidence.json、attachment-matrix.json、bypass-matrix.json、legacy-restore.json。

CSP 归档 20261117T055540.601220Z.json：app.js:292 的 style-src-attr，应用主帧 enforce 15、report 15；模板位于 app.js:193。无 script-src 或查看器内部事件。旧的两条空来源:4 script-src 来自测试字符串求值；已改为函数 evaluate + Python 轮询。每次运行 UTC 时间戳保留原始文档 URL、来源帧和归并文件，扩展内部不计应用统计，同源 PDF 仍计入。提交 4 前仍只观测。

测试技术修复记录：不用 wait_for_function 字符串求值；轮询使用 Playwright 等待以处理帧事件；明确 viewer-toolbar 避免重复 ID；Shadow DOM 页码用函数读取；下载使用同源下载端点而非隐藏 SVG 图标；截图返回字节直接写缓存，避免基线运行器临时路径回收。PDF 无真实渲染失败；不放宽 CSP。

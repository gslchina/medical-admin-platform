# Phase 1A 分步实施记录

## 已批准修订与提交 1

修订提交：6b54e2d；提交后完整 run_phase0 退出 0，失败 0、已知差异 11、意外通过 0、缺项 0。

Chrome 157.0.8103.52、临时合成服务真实请求实测：响应使用 no-referrer 时，原生 `/auth/login` POST 的 Origin 为 null，返回 403；JSON `/api/auth/login` POST 的 Origin 为 http://127.0.0.1:实际端口，返回 200。按用户修订保留 same-origin，不接受 Origin:null，不修改 Spec。原始证据默认 tools/.cache/phase0/1A-origin-no-referrer.json；新增真实 Chrome 测试固定两种策略的请求头及响应。

响应头通过 Handler.end_headers 统一，覆盖普通 API/静态、原生 303、BaseHTTPRequestHandler.send_error（如 HEAD/DELETE 501、HTTP/1.x 解析错误）。为覆盖早期协议解析错误，send_error 将尚未解析到版本的 HTTP/0.9 默认状态转为 HTTP/1.0 错误响应，再统一补头；已实测 400/414/431/501/505 与应用 500。合法历史 HTTP/0.9 的成功响应本身无头，不属于现代浏览器使用的 HTTP/1.x 页面响应，也不宣称其有响应头保护。连接在构造响应前已断开或底层无法写入时也不能保证头已送达，不通过吞掉异常伪造成功。

保留原强制 CSP，附加更严格的 Report-Only；tools/csp_audit.py 在 context 首次导航前注入监听，收集 directive/disposition/source/line/blockedURI，写入缓存 CSP_AUDIT.json。此时只观测，不把已有 style-src-attr 违规当作提交 4 的清零结果。

冻结 check_phase0.py 明确禁止所有业务 diff，与本阶段已批准源码修改冲突。因此 run_phase0 的完整运行明确使用 phase1_protection，报告 mode=phase1A-approved-source-scope 和实际 businessDiff；仅允许 server.py、attachments.py，保留受锁测试原始 SHA-256、批准清单一致性/暂存区、隐私忽略/追踪与 40 张截图基线校验。旧检查文件和批准清单另以 6aef540 作冻结参照并检查暂存区；没有改动它们或伪报 businessDiff 为空。超范围业务文件直接失败。提交 3、4 尚未开工。

定向响应头测试先复现缺失 Report-Only、303/标准库错误缺失 nosniff，再实现并通过；这属于新增覆盖的实施前红灯，不是全量运行出现的新回归。

提交 1 定向验证：3 项 HTTP 安全测试通过，1 项真实 Chrome Origin 对照通过；Phase 1 保护核验通过，模拟 medical_admin/db.py 越界被拒。CSP 观测为已有 style-src-attr 事件，尚未执行提交 3 的清理或提交 4 的强制升级。

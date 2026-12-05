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

## 提交 2b 全量与提交 3 定向证据

2b：2c06ea4，全量 run_phase0 退出 0；后端 124（122 通过、2 预期失败），浏览器 153（144 通过、B03 登记失败 1、预期失败 8），严格汇总失败 0、已知差异 11、意外通过 0、缺项 0；Node/smoke 0，40 截图保护通过。CSP 20261117T060930.502137Z.json 共 2536：app.js:292、应用主帧、style-src-attr enforce/report 各 1268。导航出现连接中止/重置 10053/10054 日志，未造成测试错误；未吞异常、未改服务异常处理。

提交 3 保留集中 esc：普通文本和引号属性用 esc，历史查询参数用 encodeURIComponent，动态选择器用 CSS.escape。记录 ID/batch 不能假定是 UUID（恢复保留原值），列表/人员安排/详情/科室/批量选项/历史等属性补齐转义。office.js 现有自由文本、属性及附件 URL 已使用集中 esc/encodeURIComponent，本笔没有无意义改写它或新增 security.js。

app.js:193 原 style 模板改为 data-grade-digits；插入后用有界数值（1–16）CSSOM setProperty 设置 --grade-digits；原样式规则未新增覆盖。目标强制 CSP 下新输出专项 4 项全部通过：四类载荷经过真实合成记录写入，覆盖人员姓名/工号/职务/备注、科室名称/别名、楼幢/病区、通讯录、搜索、详情、编辑、历史、办公标题/正文/备注/附件说明、Excel/JSON 导入预览；无新 DOM 注入、window.__xss 未设置、pageerror 与 CSP 事件为空。另通过真实合成备份恢复带引号和 & 的 ID/batch，核对属性原值和历史 URL 查询原值。10001 字超限输入原子拒绝，不绕过字段校验。专项归档 20261117T061632.234229Z.json（0）。

四档截图存 tools/.cache/phase0/grade-comparison/{before,after}-{1920,1440,1280,1024}.png；由 tools/capture_phase1_grade.py 在固定时间、全新临时库和隔离的内存 1234 人排版样本生成，沿用既有 SummaryCards 的视觉压力样本方式。不是医疗统计验收。旧 CSP 拦截 style 导致 1920/1440/1280 的 1234 换行；修复后数字不再断行，字号分别约 22.64/14.37/14/34px，数字宽 55.86/35.45/34.55/83.88px，按钮可用宽 88/65/53/168px，均无横向溢出。1280 的单位仍可换行，1024 与旧图基本相同；不要求逐像素等同被拦截基线。

本轮新增测试技术问题：通讯录合成样本漏填联系方式，已按真实校验补齐；办公列表和日历都有同一编辑入口，选择器收窄到 #office-list。两个问题均在新增测试本身，未放宽安全断言。run_phase0 的 Phase1 源码范围随已批准提交 3 增加 app.js/office.js；冻结 check_phase0.py、批准清单与锁定测试保持不变。提交后再执行完整闸门，最终输出以当次运行结果为准。提交 4 默认策略切换尚未执行。

提交前复核补齐目录展开、图表选择两处 CSS.escape，以及列表导出 IDs 整体 encodeURIComponent；恢复特殊科室 ID 的展开/选择、特殊联系人 ID 的历史/导出请求原值验证通过。最后一次提交 3 定向运行 4/4，14.700s，退出 0；CSP 归档 20261117T062009.040888Z.json，事件 0。

## 提交 4 证据工作表（以末尾本轮验证结论为准）

默认仅发送 TARGET_CSP 强制头；删除 CURRENT_CSP、Server.csp_mode 和观察模式专用断言，不保留重复 Report-Only。强制模式的 PDF 渲染/下载/401、HTTP 头矩阵保留。测试安全头统一 all_headers/http.client。全量运行器增加应用 CSP 违规非零退出；查看器内部事件单列，不计应用闸门。

### XSS 逐字段 × 载荷 × 显示位置

P1=`<img src=x onerror="window.__xss=1">`；P2=`"><script>window.__xss=1</script>`；P3=单双引号混合及 `<tag>`；P4=`</textarea><img src=x onerror="window.__xss=1">`；P5=10001 字超长字符串。

L=该字段位置有定向原文断言，且 __xss 未设置、无指定危险节点/事件属性、无 CSP 事件；R=字段规则拒绝且 revision 不变；U=未完成该格定向验证，不能由共享容器包含同一载荷推断；N=当前产品没有该字段的该显示位置。详情/历史的 L 按字段标签定位，编辑 L 按 name 精确定位；本轮补强前的容器级断言不算逐字段证据。N 不代表安全测试通过。

| 字段 | 载荷 | 搜索 | 详情 | 编辑 | 历史 | 导入预览 | 列表 | 浮层 |
|---|---|---|---|---|---|---|---|---|
| 人员姓名 | P1 | U-定位 | L | L | L | U-导入 | U-定位 | U-定位 |
| 人员姓名 | P2 | U-定位 | L | L | L | U-导入 | U-定位 | U-定位 |
| 人员姓名 | P3 | U-定位 | L | L | L | U-导入 | U-定位 | U-定位 |
| 人员姓名 | P4 | U-定位 | L | L | L | U-导入 | U-定位 | U-定位 |
| 人员姓名 | P5 | U-长度 | U-长度 | U-长度 | U-长度 | U-长度 | U-长度 | U-长度 |
| 人员工号 | P1 | U-定位 | L | L | L | U-导入 | U-定位 | U-定位 |
| 人员工号 | P2 | U-定位 | L | L | L | U-导入 | U-定位 | U-定位 |
| 人员工号 | P3 | U-定位 | L | L | L | U-导入 | U-定位 | U-定位 |
| 人员工号 | P4 | U-定位 | L | L | L | U-导入 | U-定位 | U-定位 |
| 人员工号 | P5 | U-长度 | U-长度 | U-长度 | U-长度 | U-长度 | U-长度 | U-长度 |
| 人员职务 | P1 | U-定位 | L | L | L | U-导入 | U-定位 | U-定位 |
| 人员职务 | P2 | U-定位 | L | L | L | U-导入 | U-定位 | U-定位 |
| 人员职务 | P3 | U-定位 | L | L | L | U-导入 | U-定位 | U-定位 |
| 人员职务 | P4 | U-定位 | L | L | L | U-导入 | U-定位 | U-定位 |
| 人员职务 | P5 | U-长度 | U-长度 | U-长度 | U-长度 | U-长度 | U-长度 | U-长度 |
| 人员备注 | P1 | U-定位 | L | L | L | U-导入 | U-定位 | U-定位 |
| 人员备注 | P2 | U-定位 | L | L | L | U-导入 | U-定位 | U-定位 |
| 人员备注 | P3 | U-定位 | L | L | L | U-导入 | U-定位 | U-定位 |
| 人员备注 | P4 | U-定位 | L | L | L | U-导入 | U-定位 | U-定位 |
| 人员备注 | P5 | U-长度 | U-长度 | U-长度 | U-长度 | U-长度 | U-长度 | U-长度 |
| 科室名 | P1 | U-定位 | L | L | L | L | U-定位 | U-定位 |
| 科室名 | P2 | U-定位 | L | L | L | U-导入 | U-定位 | U-定位 |
| 科室名 | P3 | U-定位 | L | L | L | U-导入 | U-定位 | U-定位 |
| 科室名 | P4 | U-定位 | L | L | L | U-导入 | U-定位 | U-定位 |
| 科室名 | P5 | 未到达 | 未到达 | 未到达 | 未到达 | U-导入 | 未到达 | 未到达 |
| 科室别称 | P1 | U-定位 | L | L | L | U-导入 | U-定位 | U-定位 |
| 科室别称 | P2 | U-定位 | L | L | L | U-导入 | U-定位 | U-定位 |
| 科室别称 | P3 | U-定位 | L | L | L | U-导入 | U-定位 | U-定位 |
| 科室别称 | P4 | U-定位 | L | L | L | U-导入 | U-定位 | U-定位 |
| 科室别称 | P5 | U-长度 | U-长度 | U-长度 | U-长度 | U-长度 | U-长度 | U-长度 |
| 楼幢名 | P1 | U-定位 | L | L | L | U-导入 | U-定位 | U-定位 |
| 楼幢名 | P2 | U-定位 | L | L | L | U-导入 | U-定位 | U-定位 |
| 楼幢名 | P3 | U-定位 | L | L | L | U-导入 | U-定位 | U-定位 |
| 楼幢名 | P4 | U-定位 | L | L | L | U-导入 | U-定位 | U-定位 |
| 楼幢名 | P5 | U-长度 | U-长度 | U-长度 | U-长度 | U-长度 | U-长度 | U-长度 |
| 病区名 | P1 | U-定位 | L | L | L | U-导入 | U-定位 | U-定位 |
| 病区名 | P2 | U-定位 | L | L | L | U-导入 | U-定位 | U-定位 |
| 病区名 | P3 | U-定位 | L | L | L | U-导入 | U-定位 | U-定位 |
| 病区名 | P4 | U-定位 | L | L | L | U-导入 | U-定位 | U-定位 |
| 病区名 | P5 | U-长度 | U-长度 | U-长度 | U-长度 | U-长度 | U-长度 | U-长度 |
| 通讯录姓名 | P1 | U-定位 | L | L | L | U-导入 | U-定位 | U-定位 |
| 通讯录姓名 | P2 | U-定位 | L | L | L | U-导入 | U-定位 | U-定位 |
| 通讯录姓名 | P3 | U-定位 | L | L | L | U-导入 | U-定位 | U-定位 |
| 通讯录姓名 | P4 | U-定位 | L | L | L | U-导入 | U-定位 | U-定位 |
| 通讯录姓名 | P5 | U-长度 | U-长度 | U-长度 | U-长度 | U-长度 | U-长度 | U-长度 |
| 通讯录备注 | P1 | U-定位 | L | L | L | U-导入 | U-定位 | U-定位 |
| 通讯录备注 | P2 | U-定位 | L | L | L | U-导入 | U-定位 | U-定位 |
| 通讯录备注 | P3 | U-定位 | L | L | L | U-导入 | U-定位 | U-定位 |
| 通讯录备注 | P4 | U-定位 | L | L | L | U-导入 | U-定位 | U-定位 |
| 通讯录备注 | P5 | U-长度 | U-长度 | U-长度 | U-长度 | U-长度 | U-长度 | U-长度 |
| 办公标题 | P1 | N | N | L | N | U-导入 | L | N |
| 办公标题 | P2 | N | N | L | N | U-导入 | L | N |
| 办公标题 | P3 | N | N | L | N | U-导入 | L | N |
| 办公标题 | P4 | N | N | L | N | U-导入 | L | N |
| 办公标题 | P5 | N | N | U-长度 | N | U-长度 | U-长度 | N |
| 办公说明 | P1 | N | N | L | N | U-导入 | L | N |
| 办公说明 | P2 | N | N | L | N | U-导入 | L | N |
| 办公说明 | P3 | N | N | L | N | U-导入 | L | N |
| 办公说明 | P4 | N | N | L | N | U-导入 | L | N |
| 办公说明 | P5 | N | N | U-长度 | N | U-长度 | U-长度 | N |
| 推进备注 | P1 | N | N | N | N | U-导入 | L | N |
| 推进备注 | P2 | N | N | N | N | U-导入 | L | N |
| 推进备注 | P3 | N | N | N | N | U-导入 | L | N |
| 推进备注 | P4 | N | N | N | N | U-导入 | L | N |
| 推进备注 | P5 | N | N | N | N | U-长度 | U-长度 | N |
| 负责科室文字 | P1 | N | N | L | N | U-导入 | L | N |
| 负责科室文字 | P2 | N | N | L | N | U-导入 | L | N |
| 负责科室文字 | P3 | N | N | L | N | U-导入 | L | N |
| 负责科室文字 | P4 | N | N | L | N | U-导入 | L | N |
| 负责科室文字 | P5 | N | N | U-长度 | N | U-长度 | U-长度 | N |
| 附件原名 | P1 | N | N | N | N | N | U-文件名 | U-文件名 |
| 附件原名 | P2 | N | N | N | N | N | U-文件名 | U-文件名 |
| 附件原名 | P3 | N | N | N | N | N | U-文件名 | U-文件名 |
| 附件原名 | P4 | N | N | N | N | N | U-文件名 | U-文件名 |
| 附件原名 | P5 | N | N | N | N | N | U-长度 | U-长度 |
| 附件备注 | P1 | N | N | U-定位 | N | N | L | L |
| 附件备注 | P2 | N | N | U-定位 | N | N | L | L |
| 附件备注 | P3 | N | N | U-定位 | N | N | L | L |
| 附件备注 | P4 | N | N | U-定位 | N | N | L | L |
| 附件备注 | P5 | N | N | U-长度 | N | N | U-长度 | U-长度 |

未覆盖原因编码（适用于每个对应单元格）：U-定位=未执行该字段在该位置的独立原文/DOM断言；U-导入=未逐字段验证导入预览入口；U-文件名=仅测双引号文件名，未逐载荷验证该原名；U-长度=未执行该字段的长度边界及对应显示断言；未到达=超长科室名在 Store.apply 被拒，未保存，绝不代表显示位置通过。

未覆盖说明：U 包括搜索结果中每个字段的独立定位、医学列表/浮层全载荷、绝大多数导入预览字段、附件原名完整载荷集合、除科室名外的逐字段超长输入。既有路径组测试只提供补充证据，不能填补 U；附件原名目前只有双引号样本的精确显示，含斜线的完整载荷应按文件名规则拒绝，但未在这张字段表中逐项复测。没有把未显示的字段说成可显示，也未以绕过后端规则的造数补格。后续这些是验证覆盖债务，不是已确认可利用缺陷。

### 长度边界独立证据（不与 P1–P4 的普通长度 XSS 断言混同）

允许最大值的验收条件是：逐显示位置原文字面显示、__xss 未设置且不破版；超上限的验收条件是：拒绝且数据无改动。当前没有完成最大长度逐位置浏览器验证，不能由普通长度载荷或后端拒绝推定。以下每格 U-L 的原因均为“本轮尚未执行最大长度在该位置的原文及布局断言”；不存在的位置仍沿用上表 N。超上限 U-R 的原因是“未执行该字段独立拒绝与状态不变断言”。这是真实的剩余验证范围，不声称已全覆盖。

| 字段 | 代码上限（字符） | 最大值：搜索 | 详情 | 编辑 | 历史 | 导入预览 | 列表 | 浮层 | 超上限拒绝且无改动 |
|---|---:|---|---|---|---|---|---|---|---|
| 人员姓名 | 10000 | U-L | U-L | U-L | U-L | U-L | U-L | U-L | U-R |
| 人员工号 | 10000 | U-L | U-L | U-L | U-L | U-L | U-L | U-L | U-R |
| 人员职务 | 10000 | U-L | U-L | U-L | U-L | U-L | U-L | U-L | U-R |
| 人员备注 | 10000 | U-L | U-L | U-L | U-L | U-L | U-L | U-L | U-R |
| 科室名 | 10000 | U-L | U-L | U-L | U-L | U-L | U-L | U-L | 仅 Store.apply(10001) 拒绝、revision 不变；其他入口 U-R |
| 科室别称 | 10000 | U-L | U-L | U-L | U-L | U-L | U-L | U-L | U-R |
| 楼幢名 | 10000 | U-L | U-L | U-L | U-L | U-L | U-L | U-L | U-R |
| 病区名 | 10000 | U-L | U-L | U-L | U-L | U-L | U-L | U-L | U-R |
| 通讯录姓名 | 10000 | U-L | U-L | U-L | U-L | U-L | U-L | U-L | U-R |
| 通讯录备注 | 10000 | U-L | U-L | U-L | U-L | U-L | U-L | U-L | U-R |
| 办公标题 | 120 | U-L | U-L | U-L | U-L | U-L | U-L | U-L | U-R |
| 办公说明 | 10000 | U-L | U-L | U-L | U-L | U-L | U-L | U-L | U-R |
| 推进备注 | 2000 | U-L | U-L | U-L | U-L | U-L | U-L | U-L | U-R |
| 负责科室文字 | 10000 | U-L | U-L | U-L | U-L | U-L | U-L | U-L | U-R |
| 附件原名 | 180 | U-L | U-L | U-L | U-L | U-L | U-L | U-L | U-R |
| 附件备注 | 1000 | U-L | U-L | U-L | U-L | U-L | U-L | U-L | U-R |

上限来源：db.py:94；office.py:24–25/:49/:109；attachments.py:65/:69。超过上限检查与显示证据分列，后端拒绝不会填任何显示格。

### 72 个 HTML 写入点逐项过账

“其他 1”具体指 app.js:292 的首页 content.innerHTML，调用 statHTML（原 :193）生成职称按钮。其主要变动是去掉 style 属性，改为 data-grade-digits，并在 :293 使用受限 CSSOM setProperty；仍保留 HTML 模板，非 textContent/转义/URL 编码，因此按 CSSOM 样式迁移单独分类。

每个写入点按主要处置互斥分类；原 app.js:826 的两次写入分别计数。URL/选择器编码多数位于事件处理而非 HTML 写入点；历史点兼有转义与 URL 修复，计转义，不重复计数。

| 分类 | 数量 |
|---|---:|
| 固定模板/清空/受限枚举数值 | 33 |
| 已转义保持 | 29 |
| 新增或修正转义（含辅助函数） | 9 |
| 改为 textContent | 0 |
| 单独归为 URL/选择器编码 | 0 |
| 其他：style 模板改 CSSOM | 1 |
| 合计 | 72 |

| 文件 | 原行 → 当前行 | 分类 |
|---|---|---|
| app.js | 35 → 35 | 已转义保持 |
| app.js | 77 → 77 | 已转义保持 |
| app.js | 79 → 79 | 固定模板/受限值 |
| app.js | 124 → 124 | 固定模板/受限值 |
| app.js | 129 → 129 | 已转义保持 |
| app.js | 209 → 209 | 固定模板/受限值 |
| app.js | 212 → 212 | 已转义保持 |
| app.js | 213 → 213 | 已转义保持 |
| app.js | 225 → 225 | 新增/修正转义 |
| app.js | 271 → 271 | 已转义保持 |
| app.js | 278 → 278 | 固定模板/受限值 |
| app.js | 279 → 279 | 已转义保持 |
| app.js | 284 → 284 | 已转义保持 |
| app.js | 290 → 290 | 固定模板/受限值 |
| app.js | 292 → 292 | CSSOM 替代 style |
| app.js | 315 → 316 | 已转义保持 |
| app.js | 329 → 330 | 已转义保持 |
| app.js | 355 → 356 | 已转义保持 |
| app.js | 435 → 437 | 固定模板/受限值 |
| app.js | 441 → 443 | 固定模板/受限值 |
| app.js | 488 → 490 | 已转义保持 |
| app.js | 558 → 560 | 固定模板/受限值 |
| app.js | 560 → 562 | 新增/修正转义 |
| app.js | 563 → 565 | 固定模板/受限值 |
| app.js | 573 → 575 | 固定模板/受限值 |
| app.js | 575 → 577 | 固定模板/受限值 |
| app.js | 577 → 579 | 固定模板/受限值 |
| app.js | 583 → 585 | 固定模板/受限值 |
| app.js | 584 → 586 | 新增/修正转义 |
| app.js | 586 → 588 | 固定模板/受限值 |
| app.js | 587 → 589 | 固定模板/受限值 |
| app.js | 589 → 591 | 固定模板/受限值 |
| app.js | 591 → 593 | 固定模板/受限值 |
| app.js | 592 → 594 | 固定模板/受限值 |
| app.js | 594 → 596 | 已转义保持 |
| app.js | 595 → 597 | 已转义保持 |
| app.js | 596 → 598 | 固定模板/受限值 |
| app.js | 602 → 604 | 固定模板/受限值 |
| app.js | 603 → 605 | 固定模板/受限值 |
| app.js | 604 → 606 | 新增/修正转义 |
| app.js | 660 → 662 | 固定模板/受限值 |
| app.js | 664 → 666 | 固定模板/受限值 |
| app.js | 679 → 681 | 已转义保持 |
| app.js | 684 → 686 | 固定模板/受限值 |
| app.js | 688 → 690 | 固定模板/受限值 |
| app.js | 689 → 691 | 固定模板/受限值 |
| app.js | 690 → 692 | 固定模板/受限值 |
| app.js | 699 → 701 | 已转义保持 |
| app.js | 719 → 721 | 固定模板/受限值 |
| app.js | 737 → 739 | 固定模板/受限值 |
| app.js | 760 → 762 | 已转义保持 |
| app.js | 800 → 802 | 固定模板/受限值 |
| app.js | 808 → 810 | 新增/修正转义 |
| app.js | 810 → 812 | 新增/修正转义 |
| app.js | 813 → 815 | 新增/修正转义 |
| app.js | 819 → 821 | 已转义保持 |
| app.js | 826 主内容 → 828 | 新增/修正转义 |
| app.js | 826 备份列表 → 828 | 已转义保持 |
| app.js | 829 → 831 | 已转义保持 |
| app.js | 860 → 862 | 新增/修正转义 |
| app.js | 881 → 883 | 固定模板/受限值 |
| app.js | 902 → 904 | 已转义保持 |
| office.js | 22 → 22 | 固定模板/受限值 |
| office.js | 23 → 23 | 固定模板/受限值 |
| office.js | 24 → 24 | 已转义保持 |
| office.js | 34 → 34 | 已转义保持 |
| office.js | 40 → 40 | 已转义保持 |
| office.js | 47 → 47 | 已转义保持 |
| office.js | 53 → 53 | 已转义保持 |
| office.js | 56 → 56 | 已转义保持 |
| office.js | 84 → 84 | 已转义保持 |
| office.js | 112 → 112 | 已转义保持 |

app.js 本阶段所有新增/修改行（当前行号，含注释）：36, 90, 93, 193, 231, 232, 293, 365, 510, 518, 551, 562, 606, 610, 773, 777, 806, 808, 812, 816, 828, 830, 832, 876, 881。提交 4 本身不再修改 app.js。

### 剩余 CSSOM 写入

| app.js 行 | 属性 | 值域约束 |
|---:|---|---|
| 109 | Object.assign(popup.style, …) | 视口与 DOM 几何；position/right 固定，transform 两个固定值，maxHeight 60–360px；width/top/left 来自几何计算 |
| 199 | gridTemplateColumns | dataset 的人数比例 Number 值，业务来源 0–100；写入点自身未 clamp，不能声称其有局部强制约束 |
| 204 | gridTemplateColumns | 固定 1fr 1fr |
| 216 | width | Number 后 clamp 0–100%，非数值回退0 |
| 293 | --grade-digits | Number 后 clamp 1–16，非数值回退1 |

无 style HTML 模板、cssText 或 unsafe-inline。原审计曾遗漏 :109，本表明确补上。:199 的局部未 clamp 属于需要保留在报告中的约束说明，其来源为内部数值计算，未发现用户文本写入路径。

## 本轮内置文档诊断与例外

隔离服务只使用临时合成数据库，通过测试侧 patch Handler.send_header 切换目标/旧/无 CSP，不修改应用源码或响应策略。真实 Chrome，headless=True，无 route 拦截；context 首次导航前注入事件监听。原始 HTML、逐事件 URL/类型/扩展名/帧/指令/blockedURI/来源行列/sample/disposition、截图与几何值保存于 `tools/.cache/phase0/builtin-diagnostic/20261117T070123Z/evidence.json`；可复现实验脚本在缓存 diagnose_builtin.py。先前缺少类型信息的历史 3 条无法事后补造附件映射；本轮新增响应关联并在相同巡检子场景重新取证。

| view=1 类型 | 目标策略事件数 | 旧强制策略事件数 | 无 CSP 对照 |
|---|---:|---:|---|
| PNG | 3 | 3 | 0；原始响应为 PNG，生成 HTML 带 html/body/img style |
| JPEG | 3 | 3 | 未重复无 CSP（按要求只对 PNG/TXT） |
| WEBP | 3 | 3 | 同上 |
| GIF | 3 | 3 | 同上 |
| TXT（超长行） | 0 | 0 | 0；生成 pre style=word-wrap: break-word; white-space: pre-wrap |
| PDF | 0 | 0 | 不适用 |

图片每条都是 style-src-attr / inline / sourceFile空 / 行0列0 / sample空 / enforce / application-main。没有 HTML、PDF 文档或脚本指令违规。sample 空是 Chrome 未提供样本文本，不以猜测补填。旧强制策略 style-src self 下已出现同样事件，非 1A 新引入。浏览器生成 HTML 中三处 style 与图片的三条事件相符，服务仅返回原始图片字节。

分类例外仅当：顶层 /api/office/file 且 view=1；响应 MIME 为 image/* 或 text/plain；style-src-attr；inline；sourceFile空，全部同时满足。缺失 MIME、其他路径、HTML、PDF、子帧、脚本或非空来源均计入应用闸门。viewer-internal 保持独立分类。只改变工具分类，不改变 CSP，不加预览专用策略，不引入 unsafe-inline。到期条件：Phase 3 附件预览改为应用内查看后重新评估并删除本例外。

零违规口径为巡检测试加截图阶段，主 unittest 浏览器套件也收集作为额外证据；smoke 仅做原有功能检查，不接入 CSP 零违规口径。截图阶段在 context 首次导航之前监听，独立归档，其 exitCode 进入全量分类。

### 巡检 21 个子场景及需求对照

| # | 子场景 | 覆盖范围 |
|---:|---|---|
| 1 | WorkflowBrowser.test_top_navigation_and_account_menu_work_on_desktop_and_mobile | 桌面/移动导航、账户菜单、注销/登录 |
| 2 | WorkflowBrowser.test_quick_contact_compact_three_fields_and_copy | 快速联系及复制 |
| 3 | WorkflowBrowser.test_cockpit_charts_switch_select_and_keep_both_searches | 驾驶舱图表、选择与搜索浮层 |
| 4 | WorkflowBrowser.test_department_workspace_switches_sections_and_restores_bed_tab | 科室工作区标签切换 |
| 5 | WorkflowBrowser.test_edit_confirmation_dialog_return_escape_and_save | 未保存确认：返回/Esc/保存 |
| 6 | WorkflowBrowser.test_backdrop_dirty_editor_cancel_then_discard | 遮罩关闭：取消/丢弃 |
| 7 | WorkflowBrowser.test_edit_confirmation_conflict_returns_to_form | revision冲突错误返回表单 |
| 8 | WorkflowBrowser.test_person_change_director_retirement_refused_without_writes | 主任退休拒绝且无写入 |
| 9 | WorkflowBrowser.test_filtered_export_matches_visible_people_and_contacts | 人员/通讯录筛选Excel导出 |
| 10 | WorkflowBrowser.test_manual_maintenance_exchange_and_dated_confirmation | 手工维护、迁移入口、日期确认 |
| 11 | WorkflowBrowser.test_off_duty_and_rotation_dialogs_share_person_row_layout | 脱岗/轮转弹窗 |
| 12 | WorkflowBrowser.test_leader_review_requires_confirmation_and_does_not_auto_assign_deputy | 领导审核确认 |
| 13 | WorkflowBrowser.test_bulk_transfer_rebases_at_effective_date | 批量调科生效日 |
| 14 | OfficeBrowser.test_receipt_undo_phone_timeline_and_calendar | 催收回执/撤销/推进/日历 |
| 15 | OfficeBrowser.test_edit_targets_complete_templates_and_legacy | 办公编辑、应报科室、模板/旧项 |
| 16 | AttachmentBrowser.test_task_versions_download_delete_and_department_materials | 附件版本/下载/删除/科室材料 |
| 17 | AttachmentBrowser.test_failed_file_preserves_earlier_upload_and_backup_download | 附件失败保留已有文件、备份下载 |
| 18 | OutputSecurity.test_import_previews_keep_user_text_literal | Excel与旧站办公JSON迁入预览 |
| 19 | WebSecurityBrowser.test_native_pdf_preview_download_and_auth_under_target_csp | PDF原生渲染/下载/401 |
| 20 | WebSecurityBrowser.test_real_chrome_origin_under_both_referrer_policies | Referrer原生表单/JSON Origin实验 |
| 21 | Extra.test_routes_crud_previews_and_restore | 22路由、3工具弹窗、4实体新增编辑、备份恢复、PNG族中的JPEG/TXT/PDF顶层预览、404 |

| 用户需求 | 覆盖证据 | 未覆盖范围/原因 |
|---|---|---|
| 登录/注销 | 1 | 密码限流等所有异常组合未在巡检重演，另有既有测试 |
| 全部路由/标签 | 4/21 的22路由，办公/科室/床位标签 | 不是任意URL参数穷举；路由动态过滤组合未全排列 |
| 抽屉/弹窗、搜索/快速联系 | 2–7/10–12/21；详情另由输出测试 | 所有记录类型的详情/表单组合未逐一重放 |
| 人员/科室/病区/通讯录新增编辑 | 21 | 各字段枚举组合未穷举 |
| 办公事项/催收/日历 | 14–15 | 全状态组合未穷举 |
| 附件上传/预览/下载/删除 | 16–17/19/21 | 巡检顶层只PDF/JPEG/TXT；PNG/WEBP/GIF由本轮隔离诊断覆盖 |
| Excel导出 | 9 | 所有实体导出未逐一重放 |
| 备份下载与恢复 | 17/21 | 合成备份下载后通过UI恢复并检查200；未覆盖所有损坏备份变体 |
| 旧站JSON迁入预览 | 18 | 合成办公version=1 JSON通过真实文件选择/预览；不覆盖所有历史变体 |
| 未保存提示 | 5–6 | 覆盖返回/取消/丢弃/保存；不穷举所有编辑器 |
| 错误路径 | 7/8/17/19/21 | 冲突、业务拒绝、文件拒绝、401、404；未穷举所有HTTP错误分支（另有头矩阵） |

本表区分覆盖路径与未穷举组合，不宣称“所有用户可见字段XSS已验证”或“所有可能交互均已遍历”。

### 预览用户可见影响与本轮三条事件定位

320×160 合成 PNG 目标策略截图仍能显示完整图片，但图片位于左上方；无 CSP 对照是水平居中，生成样式被拦会改变定位。该表现与旧强制策略相同，属于已有表现，不隐藏视觉差异。超长行 TXT 在目标策略下按 pre-wrap 换行，没有横向溢出，第二行可见；本次 TXT 没有违规。证据：builtin-diagnostic/20261117T070123Z/target-pixel.png.png、none-pixel.png.png、target-long.txt.png（均位于 tools/.cache/phase0/）。

本轮完整巡检重现的三条事件均位于 `Extra.test_routes_crud_previews_and_restore / top-level tour.jpg`，响应 image/jpeg、扩展名 .jpg、application-main，style-src-attr / inline，sourceFile空、行0列0、sample空、enforce。三条内容相同，逐条原始记录保留。首次完整关联证据 tour/csp/20261117T070436.948766Z.json 的 scenario 已定位文件名；由于 inline 响应不发 Content-Disposition，额外登记合成样本 URL→文件名映射补足扩展名，不从 MIME 伪造扩展名，不参与安全分类。

巡检相关运行：21子场景/55覆盖项通过；应用0、查看器0、浏览器内置样式3。40截图应用0。聚合退出0。此为筛选运行，已知差异0，不替代最终全量。

本轮工具修正：事件发生时固定响应 MIME，避免同一帧/同一URL后续导航覆盖历史类型；自检先证明旧关联会误排除，修复后3个测试通过（13组窄条件边界、PDF/扩展门禁、响应关联及截图退出码）。缺失响应类型保持计入。由于inline响应没有Content-Disposition，巡检显式登记合成URL→文件名；最新补证 `tools/.cache/phase0/tour/csp/20261117T071009.257310Z.json` 三条均含 tour.jpg/.jpg，应用0、内置样式3。该次只运行Extra子场景，35是覆盖项数，不冒称完整21子场景。最终完整21场景随全量再次执行。

技术修复清单：前轮新巡检的楼层选项与备份标签定位；嵌套收集器使用唯一binding；inline响应无文件名头时用已知合成样本映射补证；响应MIME由延迟回填改为事件时冻结。均为测试/工具问题，没有放宽应用安全策略或改变受锁测试。

## 1A 收尾验证（2026-11-17，最终实现 0ed7a4f）

流式恢复曾出现既有测试临时文件清理断言失败；经40次分版本诊断确认原有响应后清理竞态（16次复现），经用户授权修复，不是“重跑通过后忽略”。修复与新增5项测试详见 1A_RESTORE_FIX.md；既有大备份测试独立进程10/10通过，未修改既有测试。

最终完整 run_phase0.py 退出0：失败0、已知差异11、意外通过0、登记缺项0。后端132（130通过+2登记预期失败），浏览器158（149通过+B03登记失败1+8登记预期失败），Node/smoke均0，40截图。CSP巡检21子场景通过，主浏览器收集应用0、查看器内部0、浏览器生成图片样式3；截图应用0。原始结果 tools/.cache/phase0/RESULTS-all.json；CSP归档 tools/.cache/phase0/csp/20261117T081922.608295Z.json，截图CSP tools/.cache/phase0/screenshots/csp/20261117T081919.970315Z.json，巡检 tools/.cache/phase0/tour/csp/20261117T080900.838346Z.json。

最大长度逐位置显示/布局与超限拒绝覆盖债务保留为Phase 2各新模板验收项；图片内置文档样式例外在Phase 3应用内查看后重评删除；完整上传副本的空间与敏感数据留存进入Phase 1D。未开始Phase 1B。

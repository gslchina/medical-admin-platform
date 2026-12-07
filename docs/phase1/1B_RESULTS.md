# Phase 1B · 真实空闲锁定结果

本地实现通过全量验收。到期直接显示原密码表单，并提示未提交的草稿已丢弃。实现于 `overhaul`，依据 Spec §3.8、§6.2、§7、§8。基础验证只使用临时合成库和回环服务。[实施计划](1B_PLAN.md)

| 本地提交 | 范围 |
|---|---|
| `1a458ff` | 计划与现有 30 项回归基线 |
| `7b7e819` | 活动接口、期限元数据与固定锁定页 |
| `d344e5e` | 普通鉴权切换、真实活动续期、预警与页面清理 |
| `39ff3f2` | 到期直接显示原密码表单和草稿提示 |

## 实现与定向证据

- 普通认证请求与状态轮询纯校验。可信键盘、鼠标和触摸操作发起活动请求，服务端在同一会话内每 60 秒至多刷新一次 30 分钟空闲期限，12 小时绝对期限继续约束会话。两端校验现有 Cookie、Host、Origin 和写 token，活动入口在每日备份分派前返回。
- 浏览器使用服务端期限显示两分钟预警。确认续期后恢复编辑焦点。自动活动请求失败后，显式「继续工作」仍可重试，续期频率继续由服务端控制。返回前台、休眠模拟和过期边界进行只读复核。不完整状态在到期前保留草稿，等待过期复核时遮蔽敏感页面。
- 确认失效后停止应用请求和重绘，清理医疗与办公草稿、数据、浮层以及上传后的延迟重绘，直接进入原登录表单，提示工作台已锁定且未提交的草稿已丢弃。输入密码并回车即可重新认证。合成浏览器时钟与服务端时钟用于验证休眠和 12 小时边界。
- 现有认证、HTTP、恢复兼容、登录设计及 Web 安全基线 30/30。活动端点 RED 首次得到预期 404，兼容回归 37/37，兼容端点最后合集 9/9。普通读取的 RED 将空闲剩余从预期 1,500,000 ms 刷新到 1,800,000 ms，关闭后相关后端 34/34。已有浏览器与色值回归 13/13，新增浏览器 7/7。[活动 RED](../../tools/.cache/phase0/1b-implementation-20261125T054701Z/1b-backend-activity-red.log) · [普通鉴权 RED](../../tools/.cache/phase0/1b-implementation-20261125T054701Z/1b-backend-passive-red.log) · [后端 GREEN](../../tools/.cache/phase0/1b-implementation-20261125T054701Z/1b-backend-passive-green.log) · [浏览器 GREEN](../../tools/.cache/phase0/1b-implementation-20261125T054701Z/1b-browser-final.log) · [既有浏览器回归](../../tools/.cache/phase0/1b-implementation-20261125T054701Z/1b-legacy-browser-regression.log)
- 新用例的导航定位、路由回调、待响应样本及合成事件目标修正均保留早期日志。上传中锁定的测试释放被拦截的临时请求，最终 7 项无页面异常。最初锁定页继承了常态页面边距，最终使用范围内的样式将新页卡片居中。[早期浏览器验证](../../tools/.cache/phase0/1b-implementation-20261125T054701Z/browser-session-green3.log) · [初次新页截图](../../tools/.cache/phase0/1b-implementation-20261125T054701Z/session-visual-first/)
- 初版独立锁定页及预警在 1920／1440／1280／1024／390 及 200% 模拟验证，12 张图。预警出现在办公编辑弹层内，按钮中心命中通过，横向溢出、页面错误和应用 CSP 违规均为 0。200% 使用 960×540 CSS 视口、DPR 2。[截图与矩阵](../../tools/.cache/phase0/1b-implementation-20261125T054701Z/session-visual-final/)

登录页沿用 §3.8 已有最终文案。Phase 2 记录的 `login.css` 色值清理涉及现有源码门禁之外的路径，留待独立授权。部署与隔离源码路径仍单独确认。反向撤回浏览器切换，再撤活动接口即可回退，持久业务数据格式保持原版本。

## 初版全量验收与截图

在 `d344e5e` 执行原顺序全量闸门，退出 0。Python 与 Chromium 同为 2026-11-25，UTC `06:01:49.642443`、本地 `14:01:49.642443+08:00`。

| 项目 | 结果 |
|---|---|
| 后端 | 200/200 通过 |
| 浏览器 | 177 通过、4 项登记预期失败。首页 62 通过、1 项登记预期失败 |
| 全量分类 | 未登记失败、意外通过、缺失登记均为 0 |
| Node、smoke、保护 | 退出 0。17 条允许路径，索引私有文件 0 |
| CSP 与截图 | 应用 CSP 0、页面错误 0。40 张常态图和 1C 结案基线逐文件 SHA-256 一致 |

[全量日志](../../tools/.cache/phase0/1b-implementation-20261125T054701Z/gate-first/full.log) · [结构化结果](../../tools/.cache/phase0/1b-implementation-20261125T054701Z/gate-first/RESULTS-all.json) · [常态截图](../../tools/.cache/phase0/1b-implementation-20261125T054701Z/gate-first/screenshots/) · [日期预检](../../tools/.cache/phase0/1b-implementation-20261125T054701Z/gate-first/preflight.json) · [1,019 条被动样本](../../tools/.cache/phase0/1b-implementation-20261125T054701Z/gate-first/gate-watchdog-20261125T060150.7880370Z-28268.csv)

## 到期直接登录验收

用户确认到期立即进入原登录表单。保留 §6.2 的两分钟预警和草稿丢弃提示。锁定路径复用 §3.8 的原密码表单，在表单上方插入固定状态提示，删除初版独立锁定页面使用的样式。普通登录沿用原模板和原生脚本。撤回 `39ff3f2` 可恢复初版独立锁定页，持久业务数据无需迁移。

- 两项新增回归断言先在初版分别因缺少密码表单而失败。修订后认证、HTTP 与 Web 安全定向验证 37/37，空闲锁定浏览器验证 7/7。验证覆盖原生表单提交、清理后的医疗和办公页面、回车重新登录和重开表单时草稿为空。[HTTP 首次失败](../../tools/.cache/phase0/1b-direct-login-20261125/1b-direct-login-http-red.log) · [浏览器首次失败](../../tools/.cache/phase0/1b-direct-login-20261125/browser-native-locked-red.log) · [HTTP 通过](../../tools/.cache/phase0/1b-direct-login-20261125/http-green.log) · [浏览器通过](../../tools/.cache/phase0/1b-direct-login-20261125/browser-native-locked-green.log)
- 使用 `967c4d0` 导出的源树作普通登录像素基线。1920／1440／1280／1024／390 和 200% 模拟均为 0 像素差异，六张 PNG 逐文件 SHA-256 一致。六档到期页均直接显示草稿提示及自动聚焦的密码框，回车各触发一次原生提交并返回工作台。预警和登录按钮可命中，横向溢出、页面错误和应用 CSP 违规均为 0。200% 使用 960×540 CSS 视口、DPR 2。[截图与矩阵](../../tools/.cache/phase0/1b-direct-login-20261125/direct-login-final/) · [基线日期预检](../../tools/.cache/phase0/1b-direct-login-20261125/ordinary-baseline/preflight.json) · [候选日期预检](../../tools/.cache/phase0/1b-direct-login-20261125/direct-login-final/preflight.json)
- 在 `39ff3f2` 执行 `.venv/Scripts/python.exe -X utf8 -B tools/run_phase0.py`，退出 0。Python 与 Chromium 同为 2026-11-25，UTC `2026-11-25T06:33:17.329257+00:00`、本地 `2026-11-25T14:33:17.329257+08:00`。后端 200/200，浏览器 177 通过、4 项登记预期失败（D2、D3、D5、D6）。未登记失败、意外通过、缺失登记均为 0，Node 和 smoke 退出 0，保护检查确认 17 条允许路径。应用 CSP 和截图页面错误均为 0，40 张常态图与初版闸门逐文件 SHA-256 一致。[全量日志](../../tools/.cache/phase0/1b-direct-login-20261125/gate-first/full.log) · [结构化结果](../../tools/.cache/phase0/1b-direct-login-20261125/gate-first/RESULTS-all.json) · [全量日期预检](../../tools/.cache/phase0/1b-direct-login-20261125/gate-first/preflight.json) · [常态对照](../../tools/.cache/phase0/1b-direct-login-20261125/gate-first/pixel-comparison.json) · [1,055 条被动样本](../../tools/.cache/phase0/1b-direct-login-20261125/gate-first/gate-watchdog-20261125T063318.5157496Z-24004.csv)
- 归档核对工具首次将截图 CSP 对象直接和整数比较，改为读取 `applicationCount` 后通过。原始闸门一次运行退出 0。[核对工具首个输出](../../tools/.cache/phase0/1b-direct-login-20261125/gate-first/artifact-verifier-first.log)

# T5 截图基线

固定时点2026-11-16T12:00:00+08:00，Asia/Shanghai，临时合成库，独立本机端口。没有使用当前正式服务或真实资料。

```powershell
.\.venv\Scripts\python.exe -B tools/capture_phase0.py
```

视口1920×1080、1440×1080、1280×1080、1024×1080；fullPage，因此PNG高度可高于视口。deviceScaleFactor=1，locale=zh-CN，reducedMotion，截图前等待字体与图片decode，移走焦点／鼠标。浏览器版本和每张SHA-256见screenshots/manifest.json。仅允许访问独立合成本机服务，外部请求拒绝。

## 提交前体积报告

40张总大小5,094,446字节，约4.86MiB，未超过10MiB，四档全部保留。若复现时超过10MiB，脚本仅保留1920／1440，1280／1024仍完整记录大小、哈希和省略原因于manifest。

## 清单

以下每项各四档，文件名为`名称-宽度.png`：

| 名称 | 当前页面与路由 |
|---|---|
| login | /，已设置合成密码的登录页 |
| overview | /#dashboard，全院总览 |
| office-home | /#office/home，办公总览 |
| office-collections | /#office/collections，材料催收台账 |
| office-calendar | /#office/calendar，完整日程历 |
| departments | /#departments，科室管理 |
| beds | /#beds，床位明细默认视图 |
| rotations | /#rotations，新员工轮转 |
| contacts | /#contacts，院内通讯录 |
| data | /#data/exchange，数据管理交换工具 |

捕获的是大修前实际页面，不提前改为v2的人员导航、今日页或抽屉。首页开放19张是D1合成旧状态的当前错误表现，规范预期12张；截图不为19背书。办公仍显示顶栏查看日期、登录仍含自动锁定文案，均属于v2已列后续修正项，此处不修。

40页无pageerror；程序逐张记录是否横向溢出。抽查登录1920、首页1440、办公总览1440及小屏各模块，检查页面实际渲染、图片就绪和数据为合成内容。像素哈希用于同环境复现追踪，跨浏览器版本或系统字体不承诺逐像素一致。

既有测试截图通过统一入口在运行时重定向到临时根，不提交也不覆盖旧评审图。smoke子进程通过tools/phase0_server.py补齐同样的临时目录保护与+08时钟；不修改既有测试文件或断言。

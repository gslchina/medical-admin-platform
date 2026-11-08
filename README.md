# 医务工作台

个人使用的本地医务管理平台，用于查询科室人员、职称结构、病区床号和联系方式，并记录日常变动。首次导入建立底账，后续以手动维护为主；支持生效日期、修改前核对与历史查询。

## 当前界面

以下为2026-11-08源码界面的合成测试资料，不含真实医院数据。

全院总览保留搜索、在职人员／目前在岗／开放床位／启用科室四项统计、科室概况和快速联系。

![全院总览](docs/reviews/skill-optimization-20261108/dashboard-1440.webp)

科室管理采用目录与综合信息分栏，查看人员、职称结构、病区床号、联系方式和历史。病区与床位仍保留独立维护入口。

![科室管理](docs/reviews/skill-optimization-20261108/departments-1440.webp)

人员详情顶部提供调整科室、职称／职务、退休／离职入口；表单优先显示相关字段，其余档案完整保留。修改先核对差异与生效日期，再确认保存。

![人员变动入口](docs/reviews/personnel-change-20261108/person-detail-1440.webp)

![调整科室](docs/reviews/personnel-change-20261108/department-1440.webp)

## 当前验证与交付状态

- 2026-11-08最新源码：60项后端测试、47项真实Chrome浏览器工作流、完整smoke通过。
- 已验证快捷维护、历史日期与完整字段保留、主任任职拦截、备份及登录；模拟视口不代表真实手机触摸兼容性。
- 合成基准：1000人员、3000床号、5230条版本记录，状态查询中位数约36ms。结果限本机macOS Chrome，不是跨平台性能保证。
- Mac arm64候选包已完成上一轮界面优化的构建和包内服务验收，**不包含随后新增的人员快捷维护**。本次交付源码，未替换正式程序；最新功能请运行源码或重新构建。
- Windows10/11实机、真实手机触摸和其他macOS版本仍未验证。

详见[人员日常变动验收](docs/人员日常变动验收-20261108.md)、[界面优化验收](docs/Skill优化验收-20261108.md)和[完整接手指南](docs/接手指南.md)。

## 运行

开发环境需要 Python 3.12（已在 3.12 验证）：

```bash
python -m pip install -r requirements.txt
python launcher.py
```

程序绑定本机 `127.0.0.1:8765`，自动打开浏览器；源码和 Windows 包的数据存放在程序旁的 `data/medical.sqlite3`，Mac 应用包存放在 `~/Library/Application Support/MedicalAdmin/`。重复启动检测已运行的本机服务。后台运行与自定义数据目录：

```bash
python -m medical_admin.server --no-browser --data-dir /path/to/private-data --port 8765
```

全部前端资源随程序提供，运行无需联网。应用自带 HTTP 服务仅用于个人本地工作流，不部署为多人网络服务。

## 已实现

- 科室、人员、病区、床位、轮转、通讯录手动新增和维护，关联详情、搜索、筛选、排序。
- 工号文本保存；全院床号唯一；关联标识稳定，名称修改不会断开关联。
- 生效日期版本、历史快照、未来变更、关联停用检查、主任任职检查、乐观并发保护。
- 人员调科、退休／离职、轮转科室自动计算、正式定科；轮转重叠检查和到期待处理。
- 人员详情提供调科、职称职务和在职状态快捷维护，读取目标生效日期的完整基线，折叠字段保留，主任及轮转限制继续校验。
- 床位批量生成和调整；初始数量台账；核对后切换明细统计；全院核定床位独立维护。
- 轮转计划复制、按月查看科室接收名单；本科默认 12 个月、硕士默认 6 个月。
- 全院通讯录，关联人员电话共用；其他部门仅作为通讯录分组。
- 标准 XLSX 模板、导入预检、空值不覆盖、原子导入、筛选导出、科室／床位汇总导出。
- 每日首次使用自动备份，保留最近 30 份每日备份；手动备份、下载、恢复前保护备份。
- 最新维护批次可撤销；后续已有工作时拒绝整批回滚，支持依据历史版本纠错。
- 单管理员首次设置密码、登录、退出登录、修改密码；业务接口统一校验会话，空闲 30 分钟自动锁定，登录失败限制重试。密码哈希独立于业务备份保存。
- 科室管理保留综合查看；科室及人员维护集中到数据管理，人员所属科室和职务必填，未定科可明确选择，无职务可填“无”。
- 请假、进修、培训、外派等独立记录，支持延期、提前结束、返回、取消和历史。科室与人员详情展示，数据管理中集中筛选，脱岗人数按人去重，不改变在职人数；首页不突出该辅助功能。

本轮使用方式和数据库版本 1 → 2 的备份迁移说明见 [人员维护与去向记录](docs/人员维护与去向记录.md)。升级前自动备份，保留所有旧档案及历史；可以恢复版本 1 的业务备份。

## Windows 免安装构建

目标为 Windows 10/11 x64。**目前没有在这两种桌面系统上完成实机验收，也没有提交预编译 EXE。** Linux 上的源码和浏览器测试不代表 Windows 兼容性验收。

在 Windows 构建电脑安装 Python 3.12 x64，执行：

```powershell
./scripts/build-windows.ps1
```

输出 `dist/MedicalAdmin-Windows-x64.zip`。最终使用电脑无需安装 Python；完整解压后运行 `MedicalAdmin.exe`，不能仅复制 EXE，须保留 `_internal` 资源目录。

仓库提供 main 推送自动触发及手动触发的 GitHub Actions 构建流程。对应版本的结果以 Actions 为准；Windows Server 构建检查不替代Windows10/11实机验收，也不意味着已有包含最新功能的发布包。

## Mac 运行与构建

Apple Silicon Mac 源码环境配置后，可双击 `启动医务工作台.command`。构建 `.app`：

```bash
PYTHON=.venv/bin/python bash scripts/build-macos.sh
```

输出 `dist/MedicalAdmin.app` 和 `dist/MedicalAdmin-macOS-arm64.zip`。已在 macOS 26.2 arm64 实际构建，并通过包内可执行文件验收；未做开发者签名、公证及其他 macOS 版本验收。资料位置、源码与应用包间迁移见 [Mac 运行与打包](docs/Mac运行与打包.md)。

## 验证

```bash
python -m unittest discover -s tests -v
node --check medical_admin/static/app.js
```

HTTP 测试需要允许绑定本机端口。浏览器测试额外需要 Playwright 和 Chromium，仅使用临时数据库，结束自动清理：

```bash
python tests/browser_smoke.py
python tests/browser_workflow.py -v
```

默认使用 Playwright 管理的 Chromium（先执行 `python -m playwright install chromium`），也可通过 `CHROMIUM_PATH` 指定已有浏览器可执行文件。

## 文档

- [人员快捷维护与验收](docs/人员日常变动验收-20261108.md)
- [界面与工作流优化验收](docs/Skill优化验收-20261108.md)
- [评估及后续规划](docs/新Skill项目评估与优化规划-20261108.md)

- [全虚拟数据测试与演示](docs/虚拟数据测试.md)
- [使用说明](docs/使用说明.md)
- [实现说明及交付边界](docs/实现说明.md)
- [本次自行验证报告](docs/验证报告.md)
- [Windows 验收清单](docs/Windows验收.md)

真实数据、备份、依赖和构建产物不会进入版本控制；仓库不附带任何医院真实资料。

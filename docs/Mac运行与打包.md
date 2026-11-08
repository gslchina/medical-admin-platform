# Mac 源码运行与应用包

> 2026-11-08交付说明：最新人员快捷维护已更新源码并通过浏览器回归。上一轮arm64候选包已完成构建及包内服务验收，但不含随后新增的人员快捷入口；本次不替换正式程序。要使用全部最新功能，请运行源码，或按下文重新构建。详见[人员日常变动验收](人员日常变动验收-20261108.md)。

## 本次实测（2026-11-02）

Apple Silicon arm64、macOS 26.2、Python 3.12.12：26 项业务、HTTP、连接生命周期与数据目录测试通过；Chrome 浏览器端到端测试通过；源码及 `.app` 内可执行文件的启动、重复启动、中文空格数据路径、Excel、备份恢复、重启持久化和退出验收通过。

产物为 `dist/MedicalAdmin.app` 和 `dist/MedicalAdmin-macOS-arm64.zip`。仅有本地 ad-hoc 签名，未做 Apple Developer 签名及公证；不代表已验证其他 macOS 版本、Intel Mac 或下载后的 Gatekeeper 行为。

## 源码运行

已有 `.venv` 时，双击项目根目录的 `启动医务工作台.command`。也可以在项目目录运行：

```bash
source .venv/bin/activate
python launcher.py
```

程序会打开默认浏览器，地址为 `http://127.0.0.1:8765`。关闭页面不会停止服务；新版源码使用顶部“管理员 → 退出程序”；尚未更新的旧应用包可能仍在左下角。

首次配置需要 Python 3.12 arm64：

```bash
python3.12 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python launcher.py
```

此次开发环境的 Python 3.12 安装在工作区上一级 `.python/` 中；该机器上的 `.venv` 依赖此路径，不应移动或复制虚拟环境给其他电脑。

## 资料位置与升级

- 源码：项目目录内 `data/medical.sqlite3`，备份在 `data/backups/`。
- Mac `.app`：`~/Library/Application Support/MedicalAdmin/medical.sqlite3`，备份在同目录 `backups/`。替换应用包不会替换资料。
- Windows：继续使用 EXE 旁的 `data/`，本次不改变便携规则。
- `--data-dir /absolute/path` 可以显式指定资料目录。

源码与 `.app` 默认是两套独立资料。切换前退出旧程序，在“数据管理”做手动备份并下载，再用新程序的恢复功能导入。恢复前程序会保护备份当前资料。不要直接覆盖数据库、合并两个 data 目录或删除旧资料。本次数据库版本仍为 1，没有结构迁移。

默认端口已运行程序时，重复启动会打开该实例。因此切换源码与应用包前，务必先从页面退出旧程序，以免误以为已经切换资料目录。

更新源码前先备份、退出服务，再更新代码并安装 requirements.txt。终端使用 `git pull --ff-only` 需要终端自身拥有仓库访问权限；GitHub 插件的登录不会自动登录本机 Git。当前检出经插件读取并核对原始 Git 对象恢复，基准为 `c01ed77`，不是从零创建的新项目。

## 构建

在 Apple Silicon Mac、Python 3.12 arm64 下执行：

```bash
PYTHON=.venv/bin/python bash scripts/build-macos.sh
```

脚本建立独立构建环境、安装固定版本 PyInstaller、运行测试、生成 `.app`、对包内可执行文件运行临时数据验收，最后压缩 ZIP。无 Apple Developer 凭据要求，不会上传公证或发布应用。构建需要联网安装依赖。

解压后双击 `MedicalAdmin.app`，也可移动到“应用程序”。下载到其他机器的未公证应用可能被 macOS 拦截，请按系统“隐私与安全性”提示检查来源并允许打开；不要关闭整个系统的安全保护。

## 开发验证

```bash
.venv/bin/python -m unittest discover -s tests -v
node --check medical_admin/static/app.js
.venv/bin/python scripts/packaged_smoke.py --source
.venv/bin/python -m pip install playwright
.venv/bin/python -m playwright install chromium
.venv/bin/python tests/browser_smoke.py
```

浏览器测试默认使用 Playwright 管理的 Chromium，也可通过 `CHROMIUM_PATH` 指向已有浏览器。本次实际使用本机 Google Chrome。测试资料全部位于系统临时目录；不对真实 data 做测试写入。

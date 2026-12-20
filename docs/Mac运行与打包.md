# Mac 试用、资料位置与构建

## 打开试用版

2026-12-20 的十入口试用包适用于 Apple 芯片 Mac。请把整个压缩包解压到新的可写文件夹，双击 **启动试用.command**。保留终端窗口，浏览器应打开 `http://127.0.0.1:18765`。首次设置单独的试用密码，限合成资料。

从网页右上角“管理员 → 退出程序”关闭服务。只关网页会保留服务。下次在同一文件夹启动。重复启动提示试用端口已占用时，先找回已打开的网页。切换版本前退出旧服务。

**不要直接双击试用包“程序”里的 MedicalAdmin.app。** 它会使用常规资料目录。试用启动器把资料指定到解压目录的 `TrialData`，与常规资料分开。签名为本地 ad-hoc，未做 Apple 开发者签名或公证。若系统拦截请先核对来源，不要关闭系统保护。

## 不同运行方式

| 启动方式 | 本机端口 | 默认资料目录 |
|---|---|---|
| 试用包的启动脚本 | 18765 | 解压文件夹内的 `TrialData/` |
| 常规 Mac 应用 | 8765 | `~/Library/Application Support/MedicalAdmin/` |
| 源码环境中的 `python launcher.py` | 8765 | 项目目录内的 `data/` |

业务数据库在对应目录的 `medical.sqlite3`，本地备份放在 `backups/`。源码与常规应用默认使用不同目录。同端口已有服务时会打开原实例，窗口样式不能证明资料来源。开发验证应另用合成库和空闲端口。

## 升级、换机与回退

1. 保留旧版程序和原资料目录。在原版“数据管理 → 备份恢复”下载独立完整备份，确认日期。会诊原档密码单独保管。勿把日备份的归档池、单个数据块、Excel 或旧站 JSON 当作完整备份。
2. 退出旧程序。正式迁移应在另行确认的环境使用兼容版本。在新环境设置管理员密码，选择“恢复完整业务备份”，核对范围后确认。程序先备份当前资料。不要拼接数据库或覆盖旧目录。
3. 用代表日期核对人员、床位、办公事项、技术授权历史与附件。会诊原档用备份对应的独立密码打开。登录密码、外部备份目录和可选接口配置均需在新机单独设置。
4. 如有差异，停止录入，保留两边的资料和恢复前副本。可在兼容版本恢复操作前的完整备份，或退出新服务后回到未变动的旧程序与原目录。不要用旧程序直接打开迁移后的数据库。

详细操作见[使用说明](使用说明.md#备份换机与恢复)。试用包只验证合成流程，不含业务资料。

## 构建与验证

本轮在 macOS 26.2 arm64、Python 3.12.12 及已有 Chrome 下构建。首版见[整体验收](phase4/integrated/实施与验收.md)。请优先使用[复验版](phase4/integrated/Mac复验.md)，它修复了启动清理对当前库别名的识别。新版已从独立解压目录验证首次启动、重复启动、十入口、中文与空格路径、旧版合成库升级、Excel 实际导入、会诊 PDF 预览与字节恢复、重启和退出。其他 macOS 版本、Intel Mac、访达双击及跨机下载后的系统放行仍未验证。

构建需要包含 `baseline-before-overhaul` 标签和受保护提交的完整 Git 历史。使用 Apple 芯片原生 Python 3.12，设置 `CHROMIUM_PATH` 指向已安装的 Chrome。下面的示例使用已经备妥的独立构建环境，含项目依赖、PyInstaller 6.22.3 与 Playwright 1.66.1。

```bash
export PYTHON=/path/to/build-env/bin/python
export CHROMIUM_PATH="/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
export MEDICAL_DIST_DIR="$(mktemp -d)/dist"
bash scripts/build-macos.sh --use-existing-env
"$PYTHON" -B scripts/package_guide.py "$MEDICAL_DIST_DIR/mac-trial.zip" \
  --mac-trial "$MEDICAL_DIST_DIR/MedicalAdmin.app"
```

脚本在打包前运行受保护的后端套件，使用临时合成库。之后生成常规应用及 ZIP，检查签名并启动包内程序自检。第二条命令再加入独立试用入口、操作说明及合成示例图，目标 ZIP 须为新文件。默认输出在 `dist/`，可用上例指定项目外目录。省略 `--use-existing-env` 会临时建环境并联网安装构建依赖，先确认安装范围。

## 单独运行全量验收

全量验收还需 Node。沿用上面的 Python 与 Chrome 环境，在仓库根目录执行。下例适用于本次检出，仓库已设置 `core.autocrlf=true`，当前终端未另传 `GIT_CONFIG_*`。括号内的变量只在这次验收中生效。

```bash
(
  set -eu
  TMPDIR="$(cd -P -- "${TMPDIR:-/tmp}" && pwd -P)"
  GIT_CONFIG_VALUE_0="$(git config --get core.autocrlf)"
  export TMPDIR GIT_CONFIG_VALUE_0 GIT_CONFIG_COUNT=1 GIT_CONFIG_KEY_0=core.autocrlf
  DEPARTMENT_SCREENSHOTS=optional-departments "$PYTHON" -B tools/run_phase0.py --suite all
)
```

macOS 的临时目录可能经由 `/var` 指向 `/private/var`。使用实际路径可让临时 Git 仓库和其中文件都按同一路径检查。构建脚本已为后端预检处理这个差异。单跑浏览器冒烟用 `"$PYTHON" -B tools/run_phase0.py --smoke-only`。普通验收写入 `tools/.cache/phase0/`，不更新已提交基线。

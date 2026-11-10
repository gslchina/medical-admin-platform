# Impeccable 引擎安装与排查

## 2026-11-10 Windows 修复记录

项目中的技能与启动器已经安装，但引擎是首次运行时另行下载的开发工具。此次失败由两项条件共同造成：Windows x64 引擎0.1.18尚未缓存，普通沙箱又不能在用户目录创建默认缓存。不是技能文件丢失，也不需要安装旧版同名npm CLI。

已通过项目自带的原始 `impeccable.cmd engine-probe` 下载固定版本，启动器按固定清单验证后运行。首次安装使用允许网络与用户目录写入的执行权限，未修改启动器、技能版本或校验清单。

- 技能版本：4.8.0；固定引擎：0.1.18。
- 平台：本机Windows AMD64。
- 默认缓存：`%USERPROFILE%\.impeccable\bin\0.1.18\impeccable.exe`。
- 下载来源：`https://github.com/pbakaus/impeccable/releases/download/engine-v0.1.18/impeccable-windows-x64.exe`。
- SHA-256：`8f61e96b0c97001546a824d79b44f46b423b560f3eb1a0cc44a8695a1b395d9f`，与项目 `engine-checksums.txt` 完全一致。
- 安装后再次以普通沙箱权限运行 `engine-probe`，返回 `impeccable-engine 0.1.18`，退出码0。
- 原先失败的 `context --target medical_admin/static/style.css` 也以普通沙箱权限成功运行，正确识别项目与目标文件，退出码0。

这说明本机引擎问题已经解决，不表示每台电脑都已安装。引擎、缓存和验证标记不提交Git，不属于医务工作台日常运行或最终安装包的依赖。

## Windows 日常使用

在项目根目录的PowerShell中调用Windows入口：

```powershell
.agents/skills/impeccable/scripts/impeccable.cmd engine-probe
.agents/skills/impeccable/scripts/impeccable.cmd context --target medical_admin/static/style.css
```

用户提到的不带扩展名 `scripts/impeccable` 是POSIX shell入口；Windows PowerShell优先使用同目录下的 `.cmd`。无需配置全局PATH或重新安装技能。

## 新电脑或受限环境

首次下载需要联网，并允许写入缓存目录。如用户目录不可写，可以将缓存设为已经被Git忽略的项目目录，不必修改上游启动器：

```powershell
$env:IMPECCABLE_HOME = Join-Path $PWD '.skill-cache/impeccable'
.agents/skills/impeccable/scripts/impeccable.cmd engine-probe
.agents/skills/impeccable/scripts/impeccable.cmd context --target medical_admin/static/style.css
```

环境变量只对当前PowerShell及其子进程生效；另开终端使用这个缓存时需要重新设置。首次安装后可离线使用已校验引擎；不要禁用校验或用 `IMPECCABLE_BIN` 绕开下载校验。

## 不属于安装失败的提示

当前项目没有 `PRODUCT.md`、`DESIGN.md` 或Impeccable专用surface brief。`context` 会提示上下文尚未初始化，这与缺少引擎不同。现有项目产品和视觉依据仍在接手指南、界面设计约定和已确认规范中。局部维护可按这些文件和实际代码继续，不自动初始化或重新设计项目。

当前没有启用自动设计hook，后续界面工作完成时应按技能流程运行手动检测。安装检测还提示技能4.8.2可更新；本次只修复固定版本引擎，未运行 `npx impeccable update`，原技能文件及锁定哈希保持不变。

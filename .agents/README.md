# 医务工作台项目技能

## 项目助手

[项目助手](skills/workbench-assistant/SKILL.md)由本项目维护，配合[协作规则](../AGENTS.md#3-工作方式)理解依赖上文的简短表达。照常说话即可。无需安装依赖或配置全局插件。下方锁定清单只记录引入的上游技能。

## 设计与文案技能

[工作台界面设计](skills/workbench-design/SKILL.md)由本项目维护。界面任务按主规范选模板、复用已有变量，用隔离合成数据检查四档宽度和 200% 缩放。下列上游技能按需辅助。

已安装以下上游技能，供支持 `.agents/skills/` 的 Codex 或其他 Agent Skills 工具发现。当前会话的云技能菜单不一定热更新；可直接读取本地文件，后续会话重新打开项目发现技能。

| 技能 | 来源 | 固定提交 |
| --- | --- | --- |
| impeccable | https://github.com/pbakaus/impeccable | 687bc381bc9091bf252c0a05303640561014a425 |
| ui-ux-pro-max | https://github.com/nextlevelbuilder/ui-ux-pro-max-skill | b7d5353e0130feb8c5574ef1251f8a1db1873ccb |
| web-design-guidelines | https://github.com/vercel-labs/agent-skills | 1a2c79d4e6c4a2283dc2c614b6538cbe1ed5ca62 |
| humanizer | https://github.com/blader/humanizer | 0ef9fe5bc3572734fd3ae6c448fe00a30cd5dcf0 |

`skills.lock.json` 记录来源路径、适配说明与每个安装文件的 SHA-256。Impeccable 和 Vercel 技能入口原样复制；UI/UX Pro Max 入口采用该提交的上游 Codex 模板生成，数据、脚本和参考文件保留。未执行 npm 安装脚本，未安装全局插件或项目 hooks。

许可证：Impeccable Apache-2.0、UI/UX Pro Max MIT、Humanizer MIT；Vercel 仓库 README 声明 MIT，原仓库没有独立 LICENSE 文件，该声明来源记录在对应目录。

## 使用

任务选择规则见根目录 AGENTS.md。

UI/UX 的本地检索示例（项目根目录）：

```sh
python3 .agents/skills/ui-ux-pro-max/scripts/search.py "keyboard focus modal" --domain ux -n 2
```

Impeccable 首次运行会从上游 GitHub release 下载其入口固定的 engine 0.1.18，校验 `engine-checksums.txt` 后运行。不要禁用校验。Linux/macOS 可将缓存放在项目忽略目录，Windows 使用 `scripts/impeccable.cmd`：

```sh
IMPECCABLE_HOME="$PWD/.skill-cache/impeccable" .agents/skills/impeccable/scripts/impeccable engine-probe
```

引擎支持 macOS arm64，但本次只在 Linux x64 上验证下载校验和 engine-probe。Mac/Windows 引擎需在对应平台首次校验运行，不将本次结果描述为这两平台已测试。

web-design-guidelines 没有本地执行器。Agent 阅读入口后按其指令获取最新在线规范并审查代码；入口固定提交不等于远端规范永远固定。如需离线审查，应说明使用的是哪份快照，不能声称读取了最新规范。

Humanizer 3.1.0 为纯文档技能，安装原始入口、MIT 许可证和 Codex 展示元数据，不需要执行器或额外依赖。可用 `$humanizer` 指定文案编辑任务；文件模式只修改 prose，代码块、命令、路径、YAML 与链接目标保持原样。

## 本次安装检查

- 四个目录共 144 个清单文件的 SHA-256 一致。
- 四个 SKILL.md 的名称和说明入口存在。
- UI/UX Pro Max 使用 `.agents/skills/...`，无 Claude 专用变量或未展开模板；`keyboard focus modal` 检索返回匹配的 UX 规范。
- Impeccable shell 入口语法检查通过；下载引擎校验通过，返回 `impeccable-engine 0.1.18`。
- Humanizer 原始入口与展示元数据哈希匹配，名称和版本为 humanizer / 3.1.0。
- 上一轮已成功读取 Vercel 入口指定的在线规则；其后审查仍需按入口要求重新获取。

这些检查说明安装文件和工具入口可用，不代表技能已完成本项目的设计审查或保证任意 Agent 的输出质量。本次没有改业务代码、界面或数据库，也没有运行会生成设计上下文的 init/context 命令。

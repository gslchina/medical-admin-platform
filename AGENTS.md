# 项目与技能使用

先阅读 `docs/接手指南.md`，以当前代码和用户后续要求核实其中的状态。保护真实资料、数据库和备份；测试使用临时数据目录。

## 前端技能按任务选择

项目级技能位于 `.agents/skills/`。先选择当前任务需要的技能，再阅读对应 `SKILL.md`；不要默认把三个技能全文同时加载或连续执行。

- 现有后台布局、组件、交互和视觉打磨：首选 `impeccable`。医务平台的业务页面属于 **Operate** 模式；保持信息密度、可扫描性、熟悉的控件和既有业务语义。精修保留现有设计，改版才替换设计方向。
- 新模块的 UI/UX 方案、设计系统或针对性的规范查询：选择 `ui-ux-pro-max`，使用本机检索脚本，按实际技术栈和问题查询。当前应用为原生 HTML/CSS/JavaScript，不要默认引入 React、Tailwind 或在线字体。未经用户要求不生成或替换全局设计系统。
- 交付前界面、键盘操作、表单标签、焦点及无障碍审查：选择 `web-design-guidelines`，先只读列出问题及位置，再在获授权范围内修复。入口文件固定版本，但它引用的在线规范需按其要求重新获取；无法获取时明确说明。
- 纯业务规则、数据库、API 或打包问题：不调用以上设计技能。

用户业务要求优先于通用技能建议。中文后台及离线本机使用的约束必须保留；双主题不是本次技能安装附带的功能要求。

## 安装与运行边界

来源及文件校验记录在 `.agents/skills.lock.json`，说明见 `.agents/README.md`。升级前检查版本与本地修改，不直接覆盖。

Impeccable 引擎不提交 Git，首次使用需要下载并按上游清单校验。Linux/macOS 可使用项目缓存：

```sh
IMPECCABLE_HOME="$PWD/.skill-cache/impeccable" .agents/skills/impeccable/scripts/impeccable engine-probe
```

Windows 使用随附的 `impeccable.cmd`。技能供开发工具使用，不打包进最终用户应用，不属于日常运行依赖。

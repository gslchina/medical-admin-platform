建议采用**冷灰蓝背景、纯白容器、深色文字、医疗蓝交互**。使用语义化 CSS 变量，适配项目现有技术栈；本轮只定义规范，不应用到页面。

```css
:root {
  color-scheme: light;

  /* =========================
     1. 色彩：背景与容器
     ========================= */
  --color-bg-app: #f4f7fb;          /* 全局浅冷灰背景 */
  --color-bg-card: #ffffff;         /* 卡片、弹窗、导航 */
  --color-bg-subtle: #f8fafc;       /* 表头、次级分区 */
  --color-bg-hover: #f1f5f9;        /* 普通悬停 */
  --color-bg-selected: #eff6ff;     /* 选中行、当前导航 */
  --color-bg-disabled: #f1f5f9;
  --color-overlay: rgb(15 23 42 / 32%);

  /* 边框与分割线 */
  --color-border: #e2e8f0;
  --color-divider: #edf1f5;
  --color-border-strong: #cbd5e1;
  --color-border-control: #8494aa;  /* 需要明确轮廓的输入控件 */

  /* 文字 */
  --color-text-primary: #0f172a;    /* 标题、正文、关键数据 */
  --color-text-secondary: #52627a;  /* 辅助说明 */
  --color-text-placeholder: #64748b;
  --color-text-zero: #64748b;       /* 白色容器上的非交互零值 */
  --color-text-disabled: #94a3b8;   /* 真正不可用的内容 */
  --color-text-on-primary: #ffffff;

  /* 品牌与交互 */
  --color-primary: #2563eb;
  --color-primary-hover: #1d4ed8;
  --color-primary-active: #1e40af;
  --color-primary-soft: #eff6ff;
  --color-primary-border: #bfdbfe;
  --color-focus: #2563eb;

  /* 成功 */
  --color-success: #15803d;
  --color-success-text: #166534;
  --color-success-bg: #f0fdf4;
  --color-success-border: #bbf7d0;

  /* 警示：优先使用浅底、深橙文字 */
  --color-warning: #d97706;
  --color-warning-text: #92400e;
  --color-warning-bg: #fffbeb;
  --color-warning-border: #fde68a;

  /* 危险 */
  --color-danger: #dc2626;
  --color-danger-text: #b91c1c;
  --color-danger-bg: #fef2f2;
  --color-danger-border: #fecaca;

  /* =========================
     2. 字体与排版
     rem 按浏览器默认 16px 换算
     ========================= */
  --font-sans:
    system-ui, -apple-system, BlinkMacSystemFont,
    "Segoe UI", "PingFang SC", "Microsoft YaHei",
    "Noto Sans CJK SC", sans-serif;

  /* 数字默认沿用界面字体，通过 tabular-nums 等宽对齐 */
  --font-numeric: var(--font-sans);

  /* 仅用于确实需要整段等宽的编码、技术内容 */
  --font-mono:
    ui-monospace, "SFMono-Regular", Consolas,
    "Liberation Mono", monospace;

  --font-weight-regular: 400;
  --font-weight-medium: 500;
  --font-weight-semibold: 600;
  --font-weight-bold: 700;

  --font-size-h1: 1.75rem;          /* 28px：页面标题 */
  --font-size-h2: 1.25rem;          /* 20px：主要模块标题 */
  --font-size-h3: 1rem;             /* 16px：子模块标题 */
  --font-size-body: 0.875rem;       /* 14px：桌面正文、表格 */
  --font-size-label: 0.8125rem;     /* 13px：表单标签、表头 */
  --font-size-caption: 0.75rem;     /* 12px：辅助说明 */
  --font-size-metric: 2.25rem;      /* 36px：统计指标 */
  --font-size-phone: 1.125rem;      /* 18px：分机、联系电话 */

  --font-weight-heading: 600;
  --font-weight-body: 400;
  --font-weight-label: 500;
  --font-weight-metric: 600;
  --font-weight-phone: 600;

  --line-height-heading: 1.3;
  --line-height-body: 1.6;
  --line-height-caption: 1.5;
  --line-height-number: 1.2;

  --numeric-variant: tabular-nums lining-nums;
  --numeric-letter-spacing: 0;

  /* =========================
     3. 间距：4px 基数、8px 主网格
     ========================= */
  --space-0: 0;
  --space-1: 0.25rem;               /* 4px */
  --space-2: 0.5rem;                /* 8px */
  --space-3: 0.75rem;               /* 12px */
  --space-4: 1rem;                  /* 16px */
  --space-5: 1.25rem;               /* 20px */
  --space-6: 1.5rem;                /* 24px */
  --space-8: 2rem;                  /* 32px */
  --space-10: 2.5rem;               /* 40px */
  --space-12: 3rem;                 /* 48px */

  --page-padding: var(--space-8);
  --section-gap: var(--space-6);
  --card-padding: var(--space-6);
  --field-gap: var(--space-4);
  --control-gap: var(--space-2);

  --table-cell-padding-x: var(--space-4);
  --table-cell-padding-y: var(--space-3);
  --control-height: 2.5rem;         /* 40px */

  /* =========================
     4. 圆角与边框
     ========================= */
  --radius-sm: 0.375rem;            /* 6px */
  --radius-md: 0.5rem;              /* 8px */
  --radius-lg: 0.75rem;             /* 12px */
  --radius-xl: 1rem;                /* 16px */

  --radius-card: var(--radius-lg);
  --radius-control: var(--radius-md);
  --radius-dialog: var(--radius-xl);
  --border-width: 1px;

  /* =========================
     5. 阴影与焦点
     ========================= */
  --shadow-card:
    0 2px 8px rgb(15 23 42 / 4%);

  --shadow-popover:
    0 6px 20px rgb(15 23 42 / 10%);

  --shadow-dialog:
    0 16px 48px rgb(15 23 42 / 16%);

  --focus-width: 2px;
  --focus-offset: 2px;
}

/* 窄屏只调整基础尺度，不改变视觉体系 */
@media (max-width: 760px) {
  :root {
    --font-size-h1: 1.5rem;         /* 24px */
    --font-size-body: 1rem;        /* 16px */
    --font-size-metric: 2rem;       /* 32px */

    --page-padding: var(--space-4);
    --card-padding: var(--space-4);
    --section-gap: var(--space-4);
    --control-height: 2.75rem;      /* 44px */
  }
}
```

后续页面统一遵循以下规则：

- **白色导航、白色卡片、冷灰蓝页面背景**；当前导航使用浅蓝底和蓝色文字。原有木纹、羊皮纸、金属边框及复古渐变全部退出。
- **蓝色用于可操作内容和选中状态**；普通数据以深色显示，状态色配合文字说明。
- **卡片默认12px圆角与轻阴影**；表格内部、表单分区主要用分割线，不逐层叠加阴影。
- **浅灰失效色仅用于真正不可用的内容**。仍可点击的“0”保持交互蓝，避免被误认为禁用。
- **数字使用等宽数字，不强制整段采用程序代码字体**。床位数、人数和电话号码统一使用 `font-variant-numeric: var(--numeric-variant)`；电话号码、床号、工号保留前导零，不添加千位分隔符。

这套规范的视觉重点是：**背景退后、内容清晰、蓝色交互明确、数字稳定对齐。**
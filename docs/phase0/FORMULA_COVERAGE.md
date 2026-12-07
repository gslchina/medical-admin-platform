# A4.6 金样本覆盖

Medical = tests/test_phase0_formulas.py；Browser = tests/browser_phase0_formulas.py。表中是方法名的特征部分，完整 ID 见 RESULTS-golden.json。

| 公式 | 指标 | 测试 |
|---|---|---|
| A01 | 在职人员 | Medical A01_A03 + Browser A01_A07 |
| A02 | 退休返聘 | Medical A01_A03 + Browser A02 |
| A03 | 医生／医技 | Medical A01_A03 + Browser A03_A04_D6 |
| A04 | 人员构成占比 | Browser A04 + A03_A04_D6 |
| A05 | 人员安排当前状态 | Medical A05 |
| A06 | 当前脱岗 O | Medical A06_A07 + Browser A06 |
| A07 | 目前在岗 | Medical A06_A07 + Browser A01_A07 |
| A08 | 轮转总人数 | Medical A08_A10 + Browser A08 |
| A09 | 首页在岗卡辅助轮转 | Medical A08_A10 + Browser A09 |
| A10 | 轮转／待安排派生 | Medical A08_A10 |
| A11 | 启用科室 KPI | Medical A11_A13 + Browser A11 |
| A12 | 科室在职／在岗／脱岗 | Medical A11_A13 + Browser A12 |
| A13 | 科室进修 | Medical A11_A13 + Browser A13_D6 |
| A14 | 开放床位 B | Medical A14_D1 |
| A15 | 核定床位 A | Medical A15 |
| A16 | 核定／开放差额 | Medical A16 (conditional N/A) |
| A17 | 科室床位与占比 | Medical A17_D1 |
| A18 | 首页床位全量清单 | Browser A18_D1 |
| A19 | 职称五格 | Browser A19_A20 + D4 |
| A20 | 职称卡总数 G | Browser A19_A20 + D4 |
| A21 | 预计返回 | Medical A21_A22 + Browser A21_A22 |
| A22 | 到期未确认返回 | Medical A21_A22 + Browser A21_A22 |
| A23 | 轮转阶段将结束 | Browser A23 |
| A24 | 待办督办 | Browser A24_A27 + D3 |
| A25 | 进行中催收 | Browser A24_A27 + D3 |
| A26 | 本周节点 | Browser A24_A27 + A26_A27_A33 + D3 |
| A27 | 本月已办结 | Browser A24_A27 + A26_A27_A33 + D3 |
| A28 | 督办逾期 | Browser A28 |
| A29 | 催收逾期（v2 新增，决策 D2） | Browser A29_D2 |
| A30 | 专项应报 N | Browser A30_A32 |
| A31 | 专项已收 R | Browser A30_A32 + A31_D5 |
| A32 | 专项未交／进度 | Browser A30_A32 |
| A33 | 近期七天节点 | Browser A33 + A26_A27_A33 |
| A34 | 附件数／大小 | Medical A34 + Browser A34 |

## 解释与边界

固定主时点+08:00，值与ID集合手工给定。D1/D2/D3/D4/D5/D6为已知差异，expectedFailure保持红线，意外通过会报unexpected success。没有修改既有断言。比率以基础集合验证；A16无独立展示，不发明业务入口。缺失的办公、构成分类及进修下钻按契约预期失败。

§8中周期事项、统一抽屉、真正空闲锁定、未来安全加固尚未实现，登记为后续阶段验收项，不能把测试保护层视为这些功能已通过。现有附件／HTTP／认证回归随统一入口运行。

既有测试diff：零。T4只新增金样本，并改新建的测试入口／时钟辅助器。既有旧截图输出只在运行时重定向，不改旧文件。

复核补充：A17由test_A17_D1_bed_share_denominator独立验证50.0%；A18清单和由test_A18_D1_full_list_sum独立验证12，不藏在标题预期失败之后。test_empty_frontend_zero_percentages实际渲染空库，检查两个构成0.0%、五格0.0%、G=0及NaN/Infinity不存在。

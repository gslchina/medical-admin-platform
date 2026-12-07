# 页面CSS裸色值预算与归属

独立命令：.venv/Scripts/python.exe -B tools/check_css_colors.py --json tools/.cache/phase0/css-colors.json。

未接入或修改run_phase0.py/check_phase0.py。工具只读CSS，UTF-8；默认上限60，<=60退出0，>60退出1。允许保持或减少，不接受高于当前60基线的值。新增工具测试由既有test_*.py自动发现，不修改运行器选择逻辑。

| 文件 | 当前页面裸色次数 | 后续归属 |
|---|---:|---|
| style.css | 24 | Phase 2.3 |
| login.css | 33 | Phase 1B |
| office.css | 3 | Phase 3 |
| contacts.css、styleguide.css | 0 | 持续保持0 |

token定义合法，单列40，不计入页面60。统计排除注释/字符串/URL片段，按声明属性值计数，覆盖hex、rgb/hsl/hwb/lab/lch/oklab/oklch/color函数及CSS命名色；transparent/currentColor不计为固定裸色。它是源码计数预算，不是浏览器CSS语法验证器。基线与当前均60。单元测试覆盖token排除、URL/注释/字符串排除、命名色/现代颜色函数，59/60通过、61拒绝。后续下调预算须明确提交；工具不会擅自改基线。

本轮不修改login.css/office.css，60处遗留不等于全站已满足无裸色要求。

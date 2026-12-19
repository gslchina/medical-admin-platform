# 病区与床位两个主视图 Implementation Plan

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** 把「病区与床位」收成两个主视图：工作区只查看当前楼幢和病区，维护集中承接楼幢、病区、床号、数量台账和核定的增删改。

**Architecture:** 不新增脚本文件，不改数据库。`#beds/workspace` 继续渲染双栏工作区，但画布上不再出现新增、编辑、批量、导入和「去改」按钮；本病区床号或数量行全部列出。`#beds/wards`、`#beds/beds`、`#beds/allocations`、`#beds/summary`、`#beds/config` 仍渲染现在的表和按钮，只是页首多一个「工作区 | 维护」切换，原六个标签降成维护内的分段。裸 `#beds` 和侧栏 `href="#beds"` 这一轮保持进入床位明细。范围用现有 `bedContext`，并从地址查询参数恢复。

**Tech Stack:** 现有原生页面（`medical_admin/static/app.js`、`medical_admin/static/style.css`）、Playwright 浏览器测试、项目 `.venv`。不要新依赖。

---

## 非目标（做到就停）

这一轮不要改下面这些。它们被受锁测试锁住；失败时报告，不要改测试，也不要改运行器。

- 不改 `nav` 里的 `href="#beds"`。不把裸 `#beds` 改成工作区。
- 不改、不格式化这些受锁文件：`tests/browser_smoke.py`、`tests/browser_workflow.py`、`tests/browser_csp_tour.py`、`tests/browser_summary_cards.py`、`tests/browser_phase0_formulas.py`、`tests/browser_search.py`、`tests/search.test.js`、`tests/phase0_known_differences.json`、`tools/run_phase0.py`、`docs/phase0/APPROVED_TEST_CHANGES.json`。
- 不改 `#data/buildings` 的页面身份。CSP 要求这条路由的 `page === 'data'`，并且能看见 `#list-table`。
- 不改首页 `.stat[data-go="beds/summary"]` 的目的地。
- 不改统计口径：停用病区不计入开放，明细和数量不相加，核定独立，不出现空床和使用率。
- 不新增 `medical_admin/static/ward-workspace.js`。运行器的源码允许清单里没有这个路径。
- 不 push、fetch、pull。不碰端口 8765，不打开真实库。
- 每个任务只 `git add` 该任务列出的路径。工作区里已有的其他改动保持不动。
- 新文件和改过的文本文件用 UTF-8、CRLF、无 BOM。

已批准的浏览例外见 [docs/DISCREPANCIES.md](../../docs/DISCREPANCIES.md) 的「病区与床位 · Phase 4c 浏览布局例外」。本计划把工作区再收成只读，写操作留在原台账路由里。Task 7 更新这条例外的文字。

相关现码：

- 路由分发：[medical_admin/static/app.js](../../medical_admin/static/app.js) 里 `render()`，约第 675 行。`route[1] === 'workspace'` 才进 `renderWardWorkspace()`，否则进 `renderList()`。
- 六个标签：同文件 `bedTabs()`，约第 987 行。
- 工作区写入口：`renderWardWorkspace()`、`renderWardLedger()`、`renderWardAllocation()`，约第 850–985 行。预览常量 `WARD_BED_PREVIEW_SIZE = 5`。
- 范围：`bedContext` / `pendingBedContext`，点击 `[data-bed-maintain]` 约第 1452 行。

## 共用测试命令

在仓库根目录执行。下面用 `$py` 表示项目虚拟环境：

```powershell
$py = ".\.venv\Scripts\python.exe"
```

新测试文件是 `tests/browser_ward_views.py`。只跑这一个文件：

```powershell
& $py -m unittest discover -s tests -p browser_ward_views.py -v
```

预期环境：本机已装好现有浏览器测试用的 Chromium。不要为此下载浏览器，不要启动 8765。测试自己在临时目录起回环端口。

提交用下面的形式，把路径换成该任务列出的文件。不要使用 `git add -A`。

```powershell
git add -- tests/browser_ward_views.py
git commit -m "test: describe the one behavior"
```

## 共用测试骨架

Task 1 创建文件。后面的任务只往 `WardViews` 里追加方法，不要新开测试文件，不要改 `browser_workflow.py`。

```python
# tests/browser_ward_views.py
import unittest

from playwright.sync_api import expect

import browser_workflow


class WardViews(unittest.TestCase):
    setUpClass = classmethod(browser_workflow.WorkflowBrowser.setUpClass.__func__)
    tearDownClass = classmethod(browser_workflow.WorkflowBrowser.tearDownClass.__func__)
    setUp = browser_workflow.WorkflowBrowser.setUp
    tearDown = browser_workflow.WorkflowBrowser.tearDown
    save = browser_workflow.WorkflowBrowser.save

    def open_workspace(self):
        self.page.evaluate("location.hash='beds/workspace'")
        expect(self.page.locator('#ward-directory')).to_be_visible()
```

`setUp` 已经建好科室「内科」「外科」和一名人员，并登录临时库。病区和床位由每个测试自己 `save`。

---

### Task 1: 工作区列出本病区全部床号，且没有写入口

**Files:**

- Create: `tests/browser_ward_views.py`
- Modify: `medical_admin/static/app.js`（`drawWardBedPreview`、`renderWardLedger`、`renderWardAllocation`、`renderWardWorkspace`）
- Test: `tests/browser_ward_views.py`

**Step 1: Write the failing test**

把「共用测试骨架」整段写入新文件，再追加：

```python
    def test_workspace_lists_every_bed_without_write_controls(self):
        building = self.save('buildings', dict(name='1号楼', floors=10, status='启用'), self.old)
        ward = self.save('wards', dict(
            name='一病区', building='1号楼', building_id=building, floor='3层',
            status='启用', count_mode='床位明细'), self.old)
        for number in ['001', '002', '003', '004', '005', '006']:
            self.save('beds', dict(number=number, ward=ward, department=self.b, room='301'), self.old)
        self.page.reload()
        self.open_workspace()
        record = self.page.locator('#ward-record')
        expect(record).to_contain_text('一病区')
        expect(record.locator('[data-ward-open]')).to_contain_text('6')
        for number in ['001', '002', '003', '004', '005', '006']:
            expect(record).to_contain_text(number)
        workspace = self.page.locator('#ward-directory, #ward-record')
        for selector in (
            '[data-new]', '[data-edit]', '[data-action=bulk]', '[data-action=generate-beds]',
            '[data-bed-maintain]', '[data-action=bed-summary]', 'input[type=checkbox]',
        ):
            expect(workspace.locator(selector)).to_have_count(0)
        expect(record.locator('[data-detail]')).to_have_count(0)
```

**Step 2: Run test to verify it fails**

Run: `& $py -m unittest discover -s tests -p browser_ward_views.py -v`

Expected: FAIL。当前工作区只有前 5 条，并且「编辑病区」「管理床位」「全院分配汇总」或新增病区按钮仍在。

**Step 3: Write minimal implementation**

在 `medical_admin/static/app.js` 做这几处替换，别的页面不要动。

`drawWardBedPreview` 不再截断，床号和科室改成纯文本，去掉勾选列：

```javascript
function drawWardBedPreview(beds){
 const query=wardWorkspace.query.trim().toLowerCase();
 const rows=query?beds.filter(bed=>[bed.number,bed.room,name('departments',bed.department),departmentPath(bed.department)]
  .some(value=>String(value??'').toLowerCase().includes(query))):beds;
 visibleRows=rows;
 const table=$('#ward-preview-rows');
 if(!rows.length){
  table.innerHTML=`<p class="ward-empty">${query?'没有匹配的床位':'暂无已登记床号'}</p>`;
 }else{
  table.innerHTML=`<table class="ward-record-table"><thead><tr><th scope="col">床号</th><th scope="col">房间</th><th scope="col">科室</th></tr></thead>
   <tbody>${rows.map(bed=>`<tr>
    <td>${esc(bed.number)}</td>
    <td>${esc(bed.room||'—')}</td><td>${esc(name('departments',bed.department))}</td>
   </tr>`).join('')}</tbody></table>`;
 }
 const count=$('#ward-preview-count');
 if(count)count.textContent=`${rows.length} 条`;
}
```

明细分支的 `renderWardLedger` 去掉「查看全部床位」和「批量调科」，只留搜索和计数：

```javascript
 return `<section class="panel ward-subpanel" aria-labelledby="ward-ledger-title">
  <header class="ward-subpanel-head"><h3 id="ward-ledger-title"><span class="nav-icon">${navigationIcon('beds')}</span>床位明细</h3>
   <input id="ward-bed-search" type="search" value="${esc(wardWorkspace.query)}" placeholder="搜索床号、房间或科室" aria-label="搜索本病区床位"></header>
  <div id="ward-preview-rows" class="table-wrap"></div>
  <div class="ward-ledger-foot"><small id="ward-preview-count" role="status"></small></div>
 </section>`;
```

数量分支去掉脚部的 `[data-bed-maintain]`。科室单元格改成 `esc(name('departments',group.department))`，不要调用 `ref()`。

`renderWardAllocation` 的图例同样改成纯文本，删掉整个 `<div class="actions ward-record-actions">`。

`renderWardWorkspace` 里：

- 删掉 `newWard` 和目录底部的新增按钮。
- `$('#actions')` 只保留核定数字，不要「完整台账」按钮：

```javascript
 $('#actions').innerHTML=`<span class="ward-approved">全院核定 <strong>${state.stats.approved}</strong> 张</span>`;
```

- 没有楼幢时，楼幢区域改成 `<p class="ward-empty">尚未登记楼幢。请打开维护登记。</p>`，不要 `data-go` 按钮。
- 没有病区时，右栏只留说明文字，不要新增按钮。

`WARD_BED_PREVIEW_SIZE` 删除后，确认文件里没有残留引用。`updateWardBulkAction` 可以留下，工作区不再生成 `#ward-bulk`。

**Step 4: Run test to verify it passes**

Run: `& $py -m unittest discover -s tests -p browser_ward_views.py -v`

Expected: PASS。`tearDown` 要求 `pageerror` 为空，控制台报错也算失败。

**Step 5: Commit**

```powershell
git add -- tests/browser_ward_views.py medical_admin/static/app.js
git commit -m "feat: keep the ward workspace read only"
```

---

### Task 2: 数量台账病区在工作区只显示张数对照

**Files:**

- Modify: `tests/browser_ward_views.py`
- Modify: `medical_admin/static/app.js`（仅当 Step 2 仍失败）
- Test: `tests/browser_ward_views.py::WardViews.test_quantity_ward_shows_ledger_not_bed_editor`

**Step 1: Write the failing test**

追加：

```python
    def test_quantity_ward_shows_ledger_not_bed_editor(self):
        self.save('buildings', dict(name='2号楼', floors=12, status='启用'), self.old)
        ward = self.save('wards', dict(
            name='二病区', building='2号楼', floor='5层', status='启用', count_mode='数量台账'), self.old)
        self.save('allocations', dict(ward=ward, department=self.b, count=5), self.old)
        self.save('beds', dict(number='201', ward=ward, department=self.b, room='501'), self.old)
        self.save('wards', dict(
            name='停用病区', building='2号楼', floor='6层', status='停用', count_mode='床位明细'), self.old)
        self.page.reload()
        self.open_workspace()
        self.page.locator('[data-ward-select]').filter(has_text='二病区').click()
        record = self.page.locator('#ward-record')
        expect(record).to_contain_text('数量台账')
        expect(record).to_contain_text('台账张数')
        expect(record).to_contain_text('5')
        expect(record).to_contain_text('外科')
        expect(record.locator('[data-new], [data-edit], [data-bed-maintain]')).to_have_count(0)
        disabled = self.page.locator('[data-ward-select]').filter(has_text='停用病区')
        expect(disabled).to_contain_text('停用，不计入统计')
```

**Step 2: Run test to verify it fails**

Run: `& $py -m unittest discover -s tests -p browser_ward_views.py -v`

Expected: 若 Task 1 已去掉数量分支的维护按钮，这一条可能直接 PASS。若仍 FAIL，失败点应是「查看已登记床号」或科室仍是 `data-detail` 按钮。不要为了让它失败去删已通过的行为。

**Step 3: Write minimal implementation**

只补 Task 1 没改干净的数量分支：

```javascript
 if(ward.count_mode==='数量台账'){
  const rows=groups.map(group=>`<tr><td>${esc(name('departments',group.department))}</td>
   <td class="ward-cell-number">${group.count}</td><td class="ward-cell-number">${group.detail}</td>
   <td>${bedReconciliation(group)}</td></tr>`).join('');
  return `<section class="panel ward-subpanel" aria-labelledby="ward-ledger-title">
   <header class="ward-subpanel-head"><h3 id="ward-ledger-title">数量台账</h3></header>
   ${rows?`<div class="table-wrap"><table class="ward-record-table"><thead><tr><th scope="col">科室</th><th scope="col" class="ward-cell-number">台账张数</th><th scope="col" class="ward-cell-number">已登记床号</th><th scope="col">核对情况</th></tr></thead><tbody>${rows}</tbody></table></div>`:'<p class="ward-empty">暂无纳入统计的数量记录</p>'}
  </section>`;
 }
```

停用文案沿用现有 `wardStatus()`，不要新写一套。

**Step 4: Run test to verify it passes**

Run: `& $py -m unittest discover -s tests -p browser_ward_views.py -v`

Expected: 两个测试都 PASS。

**Step 5: Commit**

```powershell
git add -- tests/browser_ward_views.py medical_admin/static/app.js
git commit -m "feat: show quantity ledgers as read only in the workspace"
```

若这一任务没有改文件，就不要空提交。

---

### Task 3: 页首只留「工作区 | 维护」，旧分段留在维护里

**Files:**

- Modify: `tests/browser_ward_views.py`
- Modify: `medical_admin/static/app.js`（新增 `bedViewSwitch`，修改 `bedTabs`、`renderWardWorkspace`、`renderList`、`renderApprovedBedsConfig`）
- Test: `tests/browser_ward_views.py`

**Step 1: Write the failing test**

追加：

```python
    def test_two_views_keep_legacy_maintenance_selectors(self):
        ward = self.save('wards', dict(
            name='一病区', building='1号楼', floor='3层', status='启用', count_mode='床位明细'), self.old)
        self.save('beds', dict(number='001', ward=ward, department=self.b, room='301'), self.old)
        self.page.reload()
        self.open_workspace()
        switch = self.page.locator('[aria-label="病区与床位视图"]')
        expect(switch.get_by_role('button', name='工作区', exact=True)).to_have_attribute('aria-pressed', 'true')
        expect(self.page.locator('[data-tab=wards]')).to_have_count(0)
        switch.get_by_role('button', name='维护', exact=True).click()
        expect(self.page.locator('#list-table')).to_be_visible()
        expect(self.page.locator('[data-tab=beds]')).to_have_attribute('aria-pressed', 'true')
        expect(self.page.locator('[data-tab=wards]')).to_be_visible()
        expect(self.page.locator('[data-action=generate-beds]')).to_be_visible()
        expect(switch.get_by_role('button', name='维护', exact=True)).to_have_attribute('aria-pressed', 'true')
        self.page.evaluate("location.hash='beds'")
        expect(self.page.locator('[data-tab=wards]')).to_be_visible()
        expect(self.page.locator('#list-table')).to_be_visible()
        self.page.evaluate("location.hash='beds/summary'")
        expect(self.page.locator('#bed-summary')).to_be_visible()
        self.page.evaluate("location.hash='data/buildings'")
        expect(self.page.locator('#list-table')).to_be_visible()
        self.assertEqual(self.page.evaluate('() => page'), 'data')
```

**Step 2: Run test to verify it fails**

Run: `& $py -m unittest discover -s tests -p browser_ward_views.py -v`

Expected: FAIL 在找不到「病区与床位视图」或工作区上仍有 `[data-tab=wards]`。

**Step 3: Write minimal implementation**

新增：

```javascript
function bedViewSwitch(){
 const workspace=location.hash.startsWith('#beds/workspace');
 const button=(label,route,pressed)=>`<button type="button" data-go="${route}" class="${pressed?'active':''}" aria-pressed="${pressed}">${label}</button>`;
 return `<div class="tabs bed-view-switch" role="group" aria-label="病区与床位视图">${button('工作区','beds/workspace',workspace)}${button('维护','beds/beds',!workspace)}</div>`;
}
```

`bedTabs()` 去掉「病区工作区」那个 `data-go="beds/workspace"` 按钮。分组的 `aria-label` 改成 `维护分段`。三个旧标签、分配汇总、楼幢与核定都留着。

这三个渲染函数在自己的 `#content` 最前面加上 `bedViewSwitch()`：

- `renderWardWorkspace` 的 `$('#content').innerHTML`
- `renderList` 里现有的 `bedTabs()` 之前（仅 `page==='beds'`）
- `renderApprovedBedsConfig`

投影不可用的那段把 `data-tab="wards"` 改成 `data-go="beds/beds"`，按钮文字改成「打开维护」。不要在工作区放写按钮。

裸 `#beds` 的分支不要改。它仍然调用 `renderList()`，因此 `[data-tab=wards]` 还在。

**Step 4: Run test to verify it passes**

Run: `& $py -m unittest discover -s tests -p browser_ward_views.py -v`

Expected: PASS。

**Step 5: Commit**

```powershell
git add -- tests/browser_ward_views.py medical_admin/static/app.js
git commit -m "feat: split ward browsing from maintenance"
```

---

### Task 4: 维护地址带回病区和科室

**Files:**

- Modify: `tests/browser_ward_views.py`
- Modify: `medical_admin/static/app.js`（`render()` 保存查询串，`renderList()` 读回 `bedContext`，`[data-bed-maintain]` 与 `clear-bed-context`）
- Test: `tests/browser_ward_views.py`

**Step 1: Write the failing test**

追加：

```python
    def test_maintenance_url_restores_ward_scope(self):
        first = self.save('wards', dict(name='一病区', building='1号楼', floor='3层', status='启用', count_mode='床位明细'), self.old)
        second = self.save('wards', dict(name='二病区', building='2号楼', floor='5层', status='启用', count_mode='床位明细'), self.old)
        self.save('beds', dict(number='101', ward=first, department=self.a, room='301'), self.old)
        self.save('beds', dict(number='102', ward=first, department=self.b, room='302'), self.old)
        self.save('beds', dict(number='201', ward=second, department=self.b, room='501'), self.old)
        self.page.reload()
        self.page.evaluate("hash => location.hash = hash", f"beds/beds?ward={first}&department={self.a}")
        expect(self.page.locator('#list-table tbody tr')).to_have_count(1)
        expect(self.page.locator('#list-table')).to_contain_text('101')
        expect(self.page.locator('#list-table')).not_to_contain_text('201')
        self.page.reload()
        expect(self.page.locator('#list-table tbody tr')).to_have_count(1)
        self.page.locator('[data-tab=beds]').click()
        expect(self.page.locator('#list-table tbody tr')).to_have_count(3)
        self.assertNotIn('ward=', self.page.evaluate('() => location.hash'))
```

**Step 2: Run test to verify it fails**

Run: `& $py -m unittest discover -s tests -p browser_ward_views.py -v`

Expected: FAIL。刷新后范围丢失，或地址里的 `ward` 没有筛到 1 行。

**Step 3: Write minimal implementation**

在 `render()` 已有的 `bedConfigQuery` 旁边加模块级变量：

```javascript
let bedQuery='';
```

`page==='beds'` 时赋值 `bedQuery=bedConfigQuery||''`。其他页面清空。

在 `renderList()` 开头、现有 `if(ledger&&bedContext&&!filter)` 之前：

```javascript
if(page==='beds'&&bedTab!=='config'&&bedTab!=='summary'&&!pendingBedContext){
 const params=new URLSearchParams(bedQuery);
 const ward=params.get('ward');
 if(ward)bedContext={ward,department:params.get('department')||'',returnDepartment:params.get('return')||''};
}
```

`[data-bed-maintain]` 分支在 `go(route)` 之前把查询串拼上。`route` 变成：

```javascript
const params=new URLSearchParams();
if(ward)params.set('ward',ward);
if(department)params.set('department',department);
if(returnDepartment)params.set('return',returnDepartment);
const route='beds/'+bedTab+(params.toString()?'?'+params.toString():'');
```

同一哈希再次进入时，现有代码会自己 `render()`。保持这个分支，但 `bedContext` 使用上面同一组字段。

`data-tab` 分支已经 `go('beds/'+bedTab)`，不要给它加查询串。这样再点「床位明细」会清掉范围，受锁用例 `test_bed_tab_reclick_clears_department_scope` 才仍成立。

`clear-bed-context` 改为先清状态，再在哈希仍带查询串时 `go('beds/'+bedTab)`，否则 `render()`。

科室页上的 `[data-bed-maintain]` 不要删。它应带着病区和科室进入维护表。

**Step 4: Run test to verify it passes**

Run: `& $py -m unittest discover -s tests -p browser_ward_views.py -v`

Expected: PASS。

**Step 5: Commit**

```powershell
git add -- tests/browser_ward_views.py medical_admin/static/app.js
git commit -m "feat: keep ward scope in the maintenance address"
```

---

### Task 5: 工作区里的全院对照只读，原汇总页仍可维护

**Files:**

- Modify: `tests/browser_ward_views.py`
- Modify: `medical_admin/static/app.js`（`wardWorkspace.panel`、`renderWardWorkspace`）
- Test: `tests/browser_ward_views.py`

**Step 1: Write the failing test**

追加。数字沿用 `WorkflowBrowser.seed_beds` 的形状：明细病区 2 张，数量病区台账 5 张、已登记 2 个，开放合计 7。

```python
    def test_workspace_hospital_compare_is_read_only_and_summary_route_stays(self):
        self.w1 = self.save('wards', dict(name='一病区', building='1号楼', floor='3层', status='启用', count_mode='床位明细'), self.old)
        self.w2 = self.save('wards', dict(name='二病区', building='2号楼', floor='5层', status='启用', count_mode='数量台账'), self.old)
        self.save('allocations', dict(ward=self.w2, department=self.b, count=5), self.old)
        for ward, number in ((self.w1, '101'), (self.w1, '102'), (self.w2, '201'), (self.w2, '202')):
            self.save('beds', dict(number=number, ward=ward, department=self.b, room='房间'+number), self.old)
        self.page.reload()
        self.open_workspace()
        self.page.get_by_role('button', name='全院对照', exact=True).click()
        hospital = self.page.locator('#ward-hospital')
        expect(hospital).to_contain_text('共 7 张')
        expect(hospital).to_contain_text('床号待补齐 3 张')
        expect(hospital).to_contain_text('数量台账')
        expect(hospital.locator('[data-bed-maintain], [data-edit], [data-new]')).to_have_count(0)
        self.page.evaluate("location.hash='beds/summary'")
        expect(self.page.locator('#bed-summary')).to_contain_text('共 7 张')
        expect(self.page.locator('#bed-summary [data-bed-maintain]')).not_to_have_count(0)
```

**Step 2: Run test to verify it fails**

Run: `& $py -m unittest discover -s tests -p browser_ward_views.py -v`

Expected: FAIL，找不到「全院对照」。

**Step 3: Write minimal implementation**

`wardWorkspace` 增加 `panel:''`。进入工作区时，若日期变了，把 `panel` 置回 `''`。不要把这个面板写进哈希。

在工作区页首切换旁边放按钮：

```javascript
<button type="button" data-ward-panel="hospital">全院对照</button>
```

点击处理放在现有 `[data-ward-building]` 分支旁边：

```javascript
else if(b.dataset.wardPanel){
 wardWorkspace.panel=b.dataset.wardPanel==='hospital'?'hospital':'';
 renderWardWorkspace();
}
```

`panel==='hospital'` 时，`#content` 仍先画 `bedViewSwitch()`，然后画只读表，不要复用带「查看床号明细」按钮的 `bedSummaryContent()`：

```javascript
function renderWardHospital(){
 const rows=state.bed_summary.map(row=>`<tr><td>${esc(name('wards',row.ward))}</td><td>${esc(name('departments',row.department))}</td><td>${row.count} 张</td><td>${row.detail} 张</td><td>${bedReconciliation(row)}</td><td>${esc(row.mode)}</td></tr>`).join('');
 return `<section id="ward-hospital" class="panel"><div class="panel-body">
  <p class="summary-total">统计日期：${esc(state.date)} · 共 ${state.stats.beds} 张</p>
  <button type="button" data-ward-panel="ward">返回本病区</button>
  <div class="table-wrap"><table><thead><tr><th>病区</th><th>科室</th><th>开放床位</th><th>已登记床号</th><th>核对情况</th><th>统计依据</th></tr></thead><tbody>${rows}</tbody></table></div>
  ${rows?'':'<p>暂无床位分配 · 0 张</p>'}
 </div></section>`;
}
```

`#beds/summary` 继续调用原来的 `bedSummaryContent()`，最后一列的维护按钮保持不动。

**Step 4: Run test to verify it passes**

Run: `& $py -m unittest discover -s tests -p browser_ward_views.py -v`

Expected: PASS。

**Step 5: Commit**

```powershell
git add -- tests/browser_ward_views.py medical_admin/static/app.js
git commit -m "feat: add a read only hospital bed comparison"
```

---

### Task 6: 维护页的句子按当前分段变化

**Files:**

- Modify: `tests/browser_ward_views.py`
- Modify: `medical_admin/static/app.js`（`renderList`、`renderApprovedBedsConfig`）
- Modify: `medical_admin/static/style.css`（只在全表把工作区撑出横向滚动时）
- Test: `tests/browser_ward_views.py`

**Step 1: Write the failing test**

追加：

```python
    def test_maintenance_subtitle_matches_the_section(self):
        self.save('wards', dict(name='一病区', building='1号楼', floor='3层', status='启用', count_mode='床位明细'), self.old)
        self.page.reload()
        expectations = {
            'beds/wards': '维护病区档案。',
            'beds/beds': '按床号维护开放床位。',
            'beds/allocations': '按病区和科室维护数量台账。',
            'beds/summary': '对照开放张数和已登记床号。',
            'beds/config?section=buildings': '维护楼幢。',
            'beds/config?section=approved': '维护全院核定。',
        }
        for route, subtitle in expectations.items():
            self.page.evaluate("hash => location.hash = hash", route)
            expect(self.page.locator('#page-subtitle')).to_have_text(subtitle)
        self.page.evaluate("location.hash='beds/wards'")
        expect(self.page.locator('#search')).to_have_attribute('placeholder', '搜索病区或别称')
        self.page.evaluate("location.hash='beds/beds'")
        expect(self.page.locator('#search')).to_have_attribute('placeholder', '搜索床号、房间或科室')
        self.open_workspace()
        expect(self.page.locator('#page-subtitle')).to_have_text('按楼幢查看病区、床位与科室分配。')
        self.page.set_viewport_size({'width': 1024, 'height': 900})
        self.assertTrue(self.page.evaluate('document.documentElement.scrollWidth<=innerWidth'))
```

**Step 2: Run test to verify it fails**

Run: `& $py -m unittest discover -s tests -p browser_ward_views.py -v`

Expected: FAIL。病区和楼幢页的副标题仍是「按床号管理开放床位，让分配调整有据可查。」

**Step 3: Write minimal implementation**

在 `renderList()` 写出床位页内容之前：

```javascript
const bedSubtitles={wards:'维护病区档案。',beds:'按床号维护开放床位。',allocations:'按病区和科室维护数量台账。',summary:'对照开放张数和已登记床号。',config:'维护楼幢。'};
const bedPlaceholders={wards:'搜索病区或别称',beds:'搜索床号、房间或科室',allocations:'搜索病区或科室'};
if(page==='beds'){
 $('#page-subtitle').textContent=bedSubtitles[bedTab]||pages.beds[2];
}
```

核定页在 `renderApprovedBedsConfig` 里把副标题设为 `维护全院核定。`。

`#search` 的 placeholder 只在 `page==='beds'` 且 `bedPlaceholders[k]` 存在时替换。其他模块继续用原来的「名称或号码」句子。

1024 宽若整页横向溢出，只改工作区现有布局类，让右栏表格在 `.table-wrap` 内滚动。不要写死新的字号和外边距。

**Step 4: Run test to verify it passes**

Run: `& $py -m unittest discover -s tests -p browser_ward_views.py -v`

Expected: PASS。

**Step 5: Commit**

```powershell
git add -- tests/browser_ward_views.py medical_admin/static/app.js medical_admin/static/style.css
git commit -m "feat: label each bed maintenance section in its own words"
```

没有改到 `style.css` 时不要把它放进这次提交。

---

### Task 7: 记下只读工作区这条例外

**Files:**

- Modify: `docs/DISCREPANCIES.md`（「病区与床位 · Phase 4c 浏览布局例外」一节）
- Test: 无新测试文件。用下面的检索当失败证据。

**Step 1: Write the failing check**

Run:

```powershell
Select-String -LiteralPath docs\DISCREPANCIES.md -Pattern '工作区只用于查看' -Quiet
```

Expected: 没有匹配，命令输出为空。PowerShell 里 `Select-String -Quiet` 无匹配时不打印 `True`。

**Step 2: Write the paragraph**

在该节现有两段之后追加一段，不要改统计口径那一段的事实：

```markdown
2026-12-09 工作区再收成只读。页首是「工作区 | 维护」。工作区保留页顶选楼、左侧病区和右侧详情，不放新增、编辑、批量、导入和去维护的行内按钮。全院对照也在工作区里只读展示。楼幢、病区、床号、数量台账和核定的增删改留在维护分段，旧地址 `#beds/wards`、`#beds/beds`、`#beds/allocations`、`#beds/summary`、`#beds/config` 继续打开这些表。侧栏和裸 `#beds` 这一轮仍进入床位明细。`#data/buildings` 仍留在数据管理。
```

**Step 3: Run the check again**

Run: 同一条 `Select-String`。

Expected: 打印 `True`。

**Step 4: Commit**

```powershell
git add -- docs/DISCREPANCIES.md
git commit -m "docs: record the read only ward workspace exception"
```

---

### Task 8: 确认旧入口还在，然后停下

**Files:**

- 不修改。这一任务只跑已经存在的受锁测试。

**Step 1: Run the new file**

Run: `& $py -m unittest discover -s tests -p browser_ward_views.py -v`

Expected: 全部 PASS，没有 pageerror。

**Step 2: Run the two frozen journeys that this plan could break**

```powershell
& $py -m unittest discover -s tests -p browser_workflow.py -v -k "test_dashboard_beds_open_count_basis_before_number_details or test_bed_tab_reclick_clears_department_scope or test_building_floor_select_and_mobile_allocation"
```

`discover -k` 若把整个文件都收集进来，就改成直接加载类。工作目录仍是仓库根，先把 `tests` 放进 `PYTHONPATH`：

```powershell
$env:PYTHONPATH = "tests"
& $py -m unittest browser_workflow.WorkflowBrowser.test_dashboard_beds_open_count_basis_before_number_details browser_workflow.WorkflowBrowser.test_bed_tab_reclick_clears_department_scope browser_workflow.WorkflowBrowser.test_building_floor_select_and_mobile_allocation -v
```

Expected: 三条都 PASS。它们分别锁住「首页进 `#bed-summary` 仍是 7 张和待补齐 3 张」「再点床号标签清掉范围」「`#beds/wards` 能新建、`#data/buildings` 仍是数据管理页」。

**Step 3: Check syntax and whitespace**

```powershell
node --check medical_admin/static/app.js
git diff --check -- medical_admin/static/app.js medical_admin/static/style.css tests/browser_ward_views.py docs/DISCREPANCIES.md
```

Expected: `node --check` 无输出且退出码 0。`git diff --check` 无输出。

**Step 4: Stop**

不要把侧栏改成默认进入工作区。那一步会让 `tests/browser_smoke.py` 第 84 行和第 128 行、以及 `browser_workflow.py` 里 `location.hash='beds'` 后立刻勾选调科的用例失败。那些改动要单独批准后另写计划。

不要提交这一步。它没有文件变化。

---

## 执行说明

实现时按 Task 1 到 Task 8 的顺序做。每一步先看测试失败，再改列出的函数。不要提前把六个标签删掉，也不要在工作区里留一个「临时」编辑按钮。

默认入口仍是床位明细。页面内部可以点「工作区」。这是有意留下的差距，不是漏做。

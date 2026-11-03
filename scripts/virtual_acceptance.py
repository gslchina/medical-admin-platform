"""Build and verify an isolated fictional hospital. Never opens production data.

Run with the project Python, --output NEW_DIRECTORY --as-of YYYY-MM-DD.
The output directory must not already exist. Browser checks are optional.
"""
import argparse
import base64
import io
import json
import os
import shlex
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import date, timedelta
from http.cookiejar import CookieJar
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from openpyxl import Workbook, load_workbook
from medical_admin.auth import Auth
from medical_admin.db import Store
from medical_admin.schema import SCHEMAS, UNASSIGNED
from medical_admin.server import Server

DEMO_PASSWORD = 'DemoTest2026!'


def seed(folder, anchor):
    store = Store(folder/'data'/'medical.sqlite3')
    baseline = f'{anchor.year}-01-01'
    def day(offset):return (anchor+timedelta(days=offset)).isoformat()
    def save(kind, data, effective=baseline, id=None):
        return store.apply([dict(entity=kind,data=data,effective=effective,id=id)],reason='全虚拟测试资料')['ids'][0]
    def update(kind, id, effective, **changes):
        row=store.current(effective)[kind][id]
        return save(kind,dict(row,**changes),effective,id)
    def batch(kind, rows):
        return store.apply([dict(entity=kind,data=row,effective=baseline) for row in rows],reason='全虚拟测试资料')['ids']

    names=['心内科','呼吸科','普外科','骨科','妇产科','儿科','检验科','影像科','超声科','旧科室（已停用）']
    departments=batch('departments',[dict(name='【虚拟】'+name,category='临床' if i<6 or i==9 else '医技',
        status='停用' if i==9 else '启用',locations=f'虚拟{i%3+1}号楼 / {i%5+1}层',notes='纯虚拟资料，无真实医院信息') for i,name in enumerate(names)])
    people=[]
    for number in range(1,128):
        if number<=108:department=departments[(number-1)//12];category='医生' if number<=72 else '医技'
        elif number<=120:department=UNASSIGNED;category='医生' if number<=114 else '医技'
        elif number<=126:department=departments[(number-121)%6];category='医生'
        else:department=UNASSIGNED;category='医生'
        row=dict(employee_no=f'{number:06}',name=f'虚拟人员{number:03}',category=category,department=department,
                 position='教学秘书' if number%17==0 else '无',title='主治医师' if category=='医生' else '主管技师',
                 grade=['正高','副高','中级','初级','未定级',''][(number-1)%6],
                 specialty='虚拟专业',education=['本科','硕士研究生','博士研究生','大专','其他'][(number-1)%5],
                 status='在职',phone=f'虚拟号码-{number:06}',short_phone=f'{number:04}',notes='仅用于功能测试')
        titles={'医生':{'正高':'主任医师','副高':'副主任医师','中级':'主治医师','初级':'住院医师'},
                '医技':{'正高':'主任技师','副高':'副主任技师','中级':'主管技师','初级':'技师'}}
        row['title']=titles[category].get(row['grade'],'')
        if 109<=number<=120:row.update(education='本科' if number<=114 else '硕士研究生',rotation_start=f'{anchor.year}-07-01')
        if number==127:row.update(education='硕士研究生',rotation_start=baseline)
        people.append(row)
    people_ids=batch('people',people)
    def person(number):return people_ids[number-1]
    for i in range(9):update('departments',departments[i],f'{anchor.year}-02-01',director=person(i*12+1))
    update('people',person(2),f'{anchor.year}-09-01',department=departments[1])
    update('people',person(3),f'{anchor.year}-10-15',grade='副高',title='副主任医师',phone='虚拟号码-更新000003')
    for number in range(121,127):update('people',person(number),f'{anchor.year}-10-01',status='退休' if number<=123 else '离职')
    update('departments',departments[6],f'{anchor.year}-10-01',name='【虚拟】检验医学科')

    rotations=[]
    for i,number in enumerate(range(109,120)):
        target=i%6 if i<6 else 6+(i-6)%3
        rotations.append(dict(person=person(number),department=departments[target],start=f'{anchor.year}-07-01',end=f'{anchor.year}-09-30',status='有效'))
        if number!=119:
            rotations.append(dict(person=person(number),department=departments[(target+1)%6 if target<6 else 6+(target-5)%3],start=f'{anchor.year}-10-01',end=f'{anchor.year}-12-31',status='有效'))
        if number<=114:
            rotations.append(dict(person=person(number),department=departments[(target+2)%6],start=f'{anchor.year+1}-01-01',end=f'{anchor.year+1}-06-30',status='有效'))
    rotations.append(dict(person=person(127),department=departments[5],start=baseline,end=f'{anchor.year}-06-30',status='有效'))
    rotation_ids=batch('rotations',rotations)
    update('people',person(127),f'{anchor.year}-07-01',department=departments[5],completed_date=f'{anchor.year}-07-01')

    wards=batch('wards',[dict(name=f'【虚拟】第{i+1}病区',building=f'虚拟{i%3+1}号楼',floor=f'{i+2}层',
        count_mode='数量台账' if i in (3,4) else '床位明细',status='停用' if i==5 else '启用',notes='虚拟病区') for i in range(6)])
    allocations=batch('allocations',[dict(ward=wards[w],department=departments[d],count=count) for w,d,count in [(3,0,15),(3,1,15),(4,6,10),(4,7,10)]])
    beds=[]
    for ward_index,left,right in [(0,(0,30),(1,20)),(1,(2,25),(3,25)),(2,(4,30),(5,20)),(3,(0,15),(1,15))]:
        for department,count in (left,right):
            for _ in range(count):
                n=len(beds)+1
                beds.append(dict(number=f'TEST-{n:04}',ward=wards[ward_index],room=f'虚拟{(n-1)//4+1:03}室',department=departments[department],notes='虚拟床位'))
    bed_ids=batch('beds',beds)
    for id in bed_ids[:5]:update('beds',id,f'{anchor.year}-10-01',department=departments[1])
    update('wards',wards[3],f'{anchor.year}-11-01',count_mode='床位明细')
    settings=save('settings',dict(name='全院核定床位',approved_beds=180))
    update('settings',settings,f'{anchor.year}-08-01',approved_beds=190)

    contacts=[dict(name=f'【虚拟】{names[i]}值班室',kind='公用',department=departments[i],phone=f'虚拟公用电话-{i:03}',status='启用') for i in range(9)]
    contacts += [dict(name=f'【虚拟】护理站{i+1}',kind='公用',group='虚拟护理组',phone=f'虚拟护理电话-{i:03}',status='启用') for i in range(4)]
    contacts += [dict(name=f'虚拟行政联系人{i+1}',kind='个人',group='虚拟行政组',phone=f'虚拟行政电话-{i:03}',status='启用') for i in range(5)]
    contacts += [dict(name=f'虚拟关联联系人{i}',kind='个人',person=person(i),status='启用',extra='虚拟其他用途号码') for i in range(1,7)]
    contacts += [dict(name=f'虚拟停用联系人{i}',kind='个人',phone=f'虚拟停用电话-{i}',status='停用') for i in range(2)]
    contact_ids=batch('contacts',contacts)

    # Dates are relative to the explicit demonstration date, never to a hidden clock.
    records=[
        (5,'请假',-3,4,'脱岗',None,None,None),
        (6,'进修',-20,60,'脱岗',None,None,None),
        (7,'培训',-2,2,'不脱岗',None,None,None),
        (8,'外派',-9,-1,'脱岗',None,None,None),
        (9,'请假',-10,-2,'脱岗',-1,None,None),
        (10,'进修',-20,-3,'脱岗',None,20,None),
        (11,'培训',5,7,'脱岗',None,None,None),
        (12,'其他',-4,5,'脱岗',None,None,-2),
        (14,'请假',-2,2,'脱岗',None,None,None),
        (14,'培训',-1,6,'脱岗',None,None,None),
        (15,'培训',-3,2,'脱岗',None,None,None),
        (15,'进修',-10,90,'脱岗',None,None,None),
        (16,'请假',-10,-2,'脱岗',None,None,None),
        (16,'进修',-5,20,'脱岗',None,None,None),
        (17,'其他',-8,-1,'不脱岗',None,None,None),
        (18,'培训',-10,20,'脱岗',-2,None,None),
        (19,'培训',0,0,'脱岗',None,None,None),
        (20,'请假',-5,5,'脱岗',None,None,-1),
        (21,'外派',-3,29,'脱岗',None,None,None),
        (22,'进修',-10,5,'脱岗',0,None,None),
    ]
    activity_ids=[]
    for index,(number,kind,start,end,detachment,returned,extended,cancelled) in enumerate(records,1):
        data=dict(person=person(number),kind=kind,start=day(start),end=day(end),destination=f'虚拟事项{index:02}：{kind}测试',
                  off_duty=detachment,status='有效',notes='纯虚拟安排，涵盖正常、延期、返回、取消、重叠等场景')
        id=save('activities',data,min(day(start),day(-30)));activity_ids.append(id)
        if returned is not None:update('activities',id,day(returned),returned=day(returned))
        if extended is not None:update('activities',id,day(-2),end=day(extended))
        if cancelled is not None:update('activities',id,day(cancelled),status='取消')

    expected=dict(people=121,doctors=79,technicians=42,departments=9,beds=200,approved=190,rotating=10,pending=2,off_duty=9,returning=5,overdue=2)
    manifest=dict(as_of=anchor.isoformat(),baseline=baseline,expected=expected,departments=departments,people=people_ids,
                  wards=wards,beds=bed_ids,allocations=allocations,rotations=rotation_ids,contacts=contact_ids,activities=activity_ids)
    (folder/'manifest.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2),encoding='utf-8')
    Auth(store.path.parent).setup(DEMO_PASSWORD)
    store.backup(store.path.parent/'backups','virtual-baseline.sqlite3')
    return store,manifest


class Client:
    def __init__(self, port):
        self.base=f'http://127.0.0.1:{port}'
        self.opener=urllib.request.build_opener(urllib.request.ProxyHandler({}),urllib.request.HTTPCookieProcessor(CookieJar()))
        self.token=''
    def request(self,path,body=None):
        request=urllib.request.Request(self.base+path,data=None if body is None else json.dumps(body).encode(),
                headers={'Content-Type':'application/json','X-App-Token':self.token})
        with self.opener.open(request,timeout=30) as response:
            raw=response.read()
            return json.loads(raw) if 'application/json' in response.headers['Content-Type'] else raw
    def login(self):
        self.token=self.request('/api/auth/status')['token']
        self.request('/api/auth/login',dict(password=DEMO_PASSWORD))
        self.token=self.request('/api/bootstrap')['token']


def verify(store, manifest, folder, browser_checks):
    checks=[];at=manifest['as_of'];base=manifest['baseline']
    server=Server(('127.0.0.1',0),store)
    thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
    client=Client(server.server_port)
    def check(label, condition):
        if not condition:raise AssertionError(label)
        checks.append(label)
    def state(day=at):return client.request('/api/state?date='+day)
    def reject(label, changes):
        before=state();revision=before['revision']
        try:client.request('/api/save',dict(changes=changes,revision=revision))
        except urllib.error.HTTPError as exc:check(label,exc.code==400)
        else:raise AssertionError(label+' unexpectedly accepted')
        check(label+'：资料与版本不变',state()==before)
    def change(entity,data,id=None,effective=at):return dict(entity=entity,data=data,id=id,effective=effective)
    try:
        stranger=Client(server.server_port)
        try:stranger.request('/api/state')
        except urllib.error.HTTPError as exc:check('未登录无法读取虚拟业务资料',exc.code==401)
        else:raise AssertionError('Authentication bypass')
        client.login();view=state()
        for key,value in manifest['expected'].items():check(f'当前统计 {key} = {value}',view['stats'][key]==value)
        check('原始人员档案共127份',len(view['data']['people'])==127)
        check('科室档案10个含停用1个',len(view['data']['departments'])==10)
        check('病区6个含停用1个',len(view['data']['wards'])==6)
        check('实际床号180张，开放总数200张，两种口径不相加',len(view['data']['beds'])==180 and view['stats']['beds']==200)
        check('20条请假进修培训安排，按人去重',len(view['data']['activities'])==20 and view['stats']['off_duty']==9)
        check('在职人员按科室汇总120人，另1人待安排',sum(d['people_count'] for d in view['data']['departments'])==120)
        check('科室脱岗汇总与全院一致',sum(d['off_duty_count'] for d in view['data']['departments'])==9)
        historical=state(base)
        check('基准日127人在职，历史未被离职退休覆盖',historical['stats']['people']==127)
        check('基准日核定180张，当前190张',historical['stats']['approved']==180)
        check('科室改名保留同一ID及历史',historical['data']['departments'][6]['name']=='【虚拟】检验科' and view['data']['departments'][6]['name']=='【虚拟】检验医学科')
        check('跨科床位调整保留全院200张',historical['stats']['beds']==view['stats']['beds']==200)
        check('基准日前无虚构记录',state(f'{int(base[:4])-1}-12-31')['stats']['people']==0)
        future=(date.fromisoformat(at)+timedelta(days=6)).isoformat()
        check('未来安排到期会继续提示，不自动回岗',state(future)['stats']['overdue']>view['stats']['overdue'])

        exports=folder/'Excel';exports.mkdir()
        for entity in SCHEMAS:
            raw=client.request(f'/api/export?entity={entity}&date={at}')
            (exports/f'{entity}-全量.xlsx').write_bytes(raw)
            wb=load_workbook(io.BytesIO(raw))
            count=wb.active.max_row-1
            if entity!='contacts':check(entity+' 全量Excel行数正确',count==len(view['data'][entity]))
            else:check('通讯录复用人员电话，无重复联系人',count==147)
            if entity=='people':check('Excel工号前导零及文本格式保留',wb.active['A2'].value=='000001' and wb.active['A2'].data_type=='s')
            wb.close()
            (exports/f'{entity}-模板.xlsx').write_bytes(client.request(f'/api/export?entity={entity}&template=1&date={at}'))
        for kind in ('departments','beds'):
            raw=client.request(f'/api/report?kind={kind}&date={at}')
            (exports/f'{kind}-汇总.xlsx').write_bytes(raw)
            wb=load_workbook(io.BytesIO(raw));check(kind+' 汇总Excel注明日期',wb.active['B1'].value==at);wb.close()
        selected=','.join(manifest['people'][:3])
        wb=load_workbook(io.BytesIO(client.request(f'/api/export?entity=people&date={at}&ids={selected}')))
        check('筛选导出仅含所选3人',wb.active.max_row==4);wb.close()

        saved=client.request('/api/backup',{})
        backup=client.request('/api/backup/download?name='+urllib.parse.quote(saved['name']))
        check('下载备份确为SQLite文件',backup.startswith(b'SQLite format 3'))
        def sheet(rows):
            wb=Workbook();wb.active.append(['工号','姓名','人员类别','所属科室','职务','在职状态','手机号'])
            for row in rows:wb.active.append(row)
            output=io.BytesIO();wb.save(output);return output.getvalue()
        correct=['009999','虚拟导入新增人员','医生','【虚拟】心内科','无','在职','虚拟导入电话']
        variants={
            '人员-正确新增.xlsx':[correct],
            '人员-未知科室错误.xlsx':[['009998']+correct[1:3]+['【虚拟】不存在的科室']+correct[4:]],
            '人员-重复工号错误.xlsx':[['009997']+correct[1:],['009997','虚拟重复工号']+correct[2:]],
            '人员-缺少必填错误.xlsx':[['009996']+correct[1:4]+['']+correct[5:]],
        }
        for name,rows in variants.items():
            raw=sheet(rows);(exports/name).write_bytes(raw)
            result=client.request('/api/import/preview',dict(entity='people',date=at,file=base64.b64encode(raw).decode()))
            check(name+' 预检结果正确',bool(result['errors'])==('错误' in name))
            if '正确' in name:
                client.request('/api/save',dict(changes=result['changes'],revision=result['revision'],reason='虚拟导入验收'))
                check('正确导入新增1人',state()['stats']['people']==122)
                again=client.request('/api/import/preview',dict(entity='people',date=at,file=base64.b64encode(raw).decode()))
                check('相同文件重导无重复人员',not again['errors'] and not again['changes'])
        # Roll back successful test mutations by restoring the verified fixture backup.
        client.request('/api/restore',dict(file=base64.b64encode(backup).decode()))
        client.token=client.request('/api/bootstrap')['token']
        check('恢复保留完整虚拟档案与统计',state()['data']==view['data'] and state()['stats']==view['stats'])

        person=view['data']['people'][0]
        reject('重复工号拒绝',[change('people',dict(person,name='虚拟重复人'))])
        reject('未知科室拒绝',[change('people',dict(person,department='missing'),id=person['id'])])
        reject('所属科室空白拒绝',[change('people',dict(person,department=''),id=person['id'])])
        reject('职务空白拒绝',[change('people',dict(person,position=''),id=person['id'])])
        reject('主任退休前需处理任职',[change('people',dict(person,status='退休'),id=person['id'])])
        reject('全院重复床号拒绝',[change('beds',view['data']['beds'][0])])
        reject('部分床号未盘点时禁止切换明细',[change('wards',dict(view['data']['wards'][4],count_mode='床位明细'),id=manifest['wards'][4])])
        reject('轮转阶段重叠拒绝',[change('rotations',dict(view['data']['rotations'][1]))])
        activity=view['data']['activities'][0]
        reject('返回日期与生效日期不一致拒绝',[change('activities',dict(activity,returned=at),id=activity['id'],effective=(date.fromisoformat(at)+timedelta(days=1)).isoformat())])
        reject('批次中第二条错误则整批回滚',[
            change('contacts',dict(name='虚拟不可留下的联系人',kind='公用',phone='虚拟电话',status='启用')),
            change('beds',view['data']['beds'][0])])
        revision=state()['revision']
        try:client.request('/api/save',dict(changes=[change('contacts',dict(name='虚拟过期窗口',kind='公用',phone='虚拟电话',status='启用'))],revision=revision-1))
        except urllib.error.HTTPError as exc:check('旧窗口版本冲突拒绝',exc.code==409)
        else:raise AssertionError('Stale revision accepted')
        check('拒绝后完整基线仍保留',state()['data']==view['data'])

        if browser_checks:verify_browser(client,manifest,folder,check)
        client.request('/api/auth/logout',{})
        try:client.request('/api/state')
        except urllib.error.HTTPError as exc:check('退出后会话立即失效',exc.code==401)
        else:raise AssertionError('Logout failed')
    finally:
        server.shutdown();server.server_close();thread.join()
    # A fresh server must reload the same dataset, credentials and history.
    reopened=Store(store.path)
    check('重新打开数据库完整保留127份人员与20条安排',len(reopened.view(at)['data']['people'])==127 and len(reopened.view(at)['data']['activities'])==20)
    write_report(folder,manifest,checks)
    return checks


def verify_browser(client,manifest,folder,check):
    from playwright.sync_api import sync_playwright, expect
    with sync_playwright() as p:
        browser=p.chromium.launch(executable_path=os.environ.get('CHROMIUM_PATH'),headless=True)
        page=browser.new_page(viewport=dict(width=1440,height=1050));errors=[]
        page.on('pageerror',lambda error:errors.append(str(error)))
        try:
            page.goto(client.base)
            page.locator('#password').fill(DEMO_PASSWORD);page.locator('#login-submit').click()
            page.wait_for_selector('.stats')
            page.locator('#asof').fill(manifest['as_of']);page.locator('#asof').dispatch_event('change')
            expect(page.locator('.stat strong').nth(0)).to_have_text('121 人')
            expect(page.locator('.stat strong').nth(2)).to_have_text('200 张')
            expect(page.locator('.personnel-overview')).to_have_count(0)
            expect(page.locator('.stats + .columns')).to_have_count(1)
            page.screenshot(path=str(folder/'首页-虚拟数据.png'),full_page=True)
            check('浏览器首页核心统计正确，科室概况直接接在统计下方',True)
            for width,height in [(1366,768),(1920,1080),(390,844)]:
                page.set_viewport_size(dict(width=width,height=height))
                check(f'首页{width}px无整页横向溢出',page.evaluate('() => document.documentElement.scrollWidth<=innerWidth'))
            page.set_viewport_size(dict(width=1440,height=1050))
            page.locator('nav a[href="#data"]').click()
            page.locator('[data-go="data/activities"]').click()
            page.locator('#activity-mode').select_option('overdue')
            expect(page.locator('#row-count')).to_have_text('2 条记录')
            check('到期名单按记录展示、首页按人去重',True)
            page.locator('nav a[href="#departments"]').click()
            expect(page.locator('#page-title')).to_have_text('科室管理')
            page.locator('tbody tr').filter(has_text='【虚拟】心内科').get_by_role('button',name='详情',exact=True).click()
            expect(page.locator('#detail-content')).to_contain_text('虚拟人员005')
            expect(page.locator('#detail-content')).to_contain_text('请假中')
            expect(page.locator('#detail-content')).to_contain_text('到期未确认')
            page.screenshot(path=str(folder/'科室详情-虚拟数据.png'),full_page=True)
            page.locator('#detail').get_by_role('button',name='虚拟人员005',exact=True).first.click()
            expect(page.locator('#detail-content')).to_contain_text('虚拟事项01')
            page.screenshot(path=str(folder/'人员详情-虚拟数据.png'),full_page=True)
            page.locator('#detail [data-close]').click()
            page.locator('nav a[href="#data"]').click();page.locator('[data-go="data/people"]').click()
            expect(page.locator('#row-count')).to_have_text('127 条记录')
            page.locator('#search').fill('000003')
            expect(page.locator('#row-count')).to_have_text('1 条记录')
            expect(page.locator('#list-table')).to_contain_text('副主任医师')
            check('人员维护可按前导零工号查询并展示历史晋升结果',True)
            check('浏览器未发生JavaScript异常',not errors)
        finally:browser.close()


def write_report(folder,manifest,checks):
    counts={'科室档案（含停用）':len(manifest['departments']),'人员档案（含离退）':len(manifest['people']),
            '病区（含停用）':len(manifest['wards']),'实际床号':len(manifest['beds']),'数量台账':len(manifest['allocations']),
            '轮转阶段':len(manifest['rotations']),'通讯录原始记录':len(manifest['contacts']),'请假进修培训记录':len(manifest['activities'])}
    lines=['# 全虚拟数据验收报告','',f'查看日期：{manifest["as_of"]}。所有姓名、号码、地点和业务资料均为合成测试资料。',
           '',f'通过 {len(checks)} 项检查；测试修改已恢复至虚拟基线。正式 data 未作为测试连接目标。','',
           '| 数据 | 数量 |','|---|---:|']+[f'| {key} | {value} |' for key,value in counts.items()]
    labels={'people':'在职人数','doctors':'在职医生','technicians':'在职医技','departments':'启用科室','beds':'开放床位',
            'approved':'核定床位','rotating':'当前轮转','pending':'待安排／轮转到期待处理','off_duty':'当前脱岗',
            'returning':'未来30天预计返回','overdue':'脱岗到期未确认'}
    lines+=['','## 当前预期统计','','| 口径 | 数值 |','|---|---:|']
    lines += [f'| {labels[key]} | {value} |' for key,value in manifest['expected'].items()]
    lines+=['','## 已通过检查','']
    lines += [f'- {label}' for label in checks]
    lines+=['','## 使用虚拟演示','',f'虚拟数据专用密码：`{DEMO_PASSWORD}`。不要用于正式资料。',
            '',f'演示入口：http://localhost:8877/ 。页面右上角选择 `{manifest["as_of"]}` 与报告核对。',
            '使用 localhost 区分正式服务的 127.0.0.1，避免两个测试窗口的登录 Cookie 相互覆盖。',
            '','Excel 目录包含当前数据、标准模板、汇总表，以及正确／错误导入示例。',
            '','虚拟测试按固定日期生成，不是长期性能测试，也不代表 Windows 桌面实测。']
    (folder/'测试报告.md').write_text('\n'.join(lines)+'\n',encoding='utf-8')
    if sys.platform=='darwin':
        binary=ROOT/'dist'/'MedicalAdmin.app'/'Contents'/'MacOS'/'MedicalAdmin'
        command=[str(binary)] if binary.is_file() else [sys.executable,str(ROOT/'launcher.py')]
        command+=['--no-browser','--port','8877','--data-dir',str(folder/'data')]
        launcher=folder/'启动虚拟测试.command'
        launcher.write_text('#!/bin/bash\nset -euo pipefail\n'+shlex.join(command)+' &\nDEMO_PID=$!\nsleep 1\n/usr/bin/open http://localhost:8877/\nwait "$DEMO_PID"\n',encoding='utf-8')
        launcher.chmod(0o755)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output',type=Path,required=True)
    parser.add_argument('--as-of',type=date.fromisoformat,required=True)
    parser.add_argument('--browser',action='store_true')
    args=parser.parse_args()
    # This fixture deliberately spans a calendar year; its report pins the view date.
    if args.as_of.month!=11 or args.as_of.day!=2:parser.error('This fixed scenario requires November 2; choose its year with --as-of YYYY-11-02.')
    folder=args.output.resolve();folder.mkdir(parents=True,exist_ok=False)
    started=time.monotonic()
    try:
        store,manifest=seed(folder,args.as_of)
        checks=verify(store,manifest,folder,args.browser)
        print(json.dumps(dict(output=str(folder),checks=len(checks),seconds=round(time.monotonic()-started,2),expected=manifest['expected']),ensure_ascii=False))
    except Exception:
        import traceback
        (folder/'测试失败.txt').write_text(traceback.format_exc(),encoding='utf-8')
        raise


if __name__=='__main__':main()

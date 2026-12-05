"""Build only synthetic databases in a newly created temporary directory."""
from __future__ import annotations
import argparse
import base64
import json
from pathlib import Path
import sys
import tempfile
import uuid
from unittest.mock import patch
from datetime import datetime

ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT),str(ROOT/'tests')]
from phase0_support import fixed_clock, NOW

def build(folder, empty=False):
    folder=Path(folder).resolve()
    # Only fresh temporary roots. Refuse repository data and any existing files.
    if folder.is_relative_to(ROOT/'data') or not folder.is_relative_to(Path(tempfile.gettempdir()).resolve()):
        raise ValueError('Fixture output must be inside the operating-system temporary root')
    folder.mkdir(parents=True,exist_ok=True)
    path=folder/'fixture.sqlite3'
    if path.exists():raise ValueError('Refusing to overwrite a database')
    from medical_admin.db import Store
    from medical_admin.office import Office
    store=Store(path)
    if empty:return store,{}
    ids={}
    def add(entity,key,values,effective='2025-01-01',update=False):
        identity=ids[key] if update else None
        with patch('medical_admin.db.uuid.uuid4',return_value=uuid.uuid5(uuid.NAMESPACE_URL,'phase0:'+key)):
            result=store.apply([dict(entity=entity,id=identity,data=values,effective=effective)])
        ids[key]=result['ids'][0]
        return ids[key]
    with fixed_clock():
        add('buildings','building',dict(name='合成医疗楼',floors=8,status='启用'))
        for key,name,parent,category in [('a','合成内科','','临床'),('b','合成外科','','临床'),
                ('child','合成内科二级组','a','临床'),('functional','合成医务科','','职能')]:
            add('departments',key,dict(name=name,parent=ids.get(parent,''),category=category,status='启用'))
        people=[('p1','医生','a','在职','正高'),('p2','医技','child','退休返聘','副高'),
            ('p3','医生','b','在职','中级'),('p4','医技','a','在职','初级'),
            ('p5','医生','','在职','未定级'),('p6','医生','','在职',''),
            ('p7','医生','','在职',''),('p8','医技','','在职','中级'),
            ('p9','医生','a','在职','正高'),('retired','医生','a','退休','正高'),
            ('left','医技','b','离职','副高')]
        for index,(key,cat,dep,status,grade) in enumerate(people,1):
            add('people',key,dict(employee_no=f'{index:04}',name='合成人员'+key,category=cat,
                department=ids.get(dep,'__unassigned__'),status=status,grade=grade,
                phone=f'1390000{index:04}',short_phone=f'00{index:02}'))
        for key,person,dep,start,end in [
            ('r5','p5','child','2026-11-01','2026-11-20'),
            ('r6','p6','a','2026-11-01','2026-11-18'),
            ('r8','p8','b','2026-11-01','2026-11-15'),
            ('r9','p9','b','2026-11-01','2026-11-15')]:
            add('rotations',key,dict(person=ids[person],department=ids[dep],start=start,end=end,status='有效'))
        p9=store.current('2026-11-16')['people'][ids['p9']]
        add('people','p9',dict(p9,completed_date='2026-11-16'),effective='2026-11-16',update=True)
        for key,person,kind,start,end,returned,off,status in [
            ('away1','p1','进修','2026-11-01','2026-11-20','','脱岗','有效'),
            ('away2','p1','培训','2026-11-10','2026-11-17','','脱岗','有效'),
            ('returned','p3','请假','2026-11-01','2026-11-20','2026-11-16','脱岗','有效'),
            ('overdue','p4','外派','2026-11-01','2026-11-15','','脱岗','有效'),
            ('rotatingAway','p6','培训','2026-11-01','2026-11-18','','脱岗','有效'),
            ('endToday','p2','其他','2026-11-01','2026-11-16','','不脱岗','有效'),
            ('cancelled','p2','其他','2026-11-01','2026-11-20','','脱岗','取消')]:
            add('activities',key,dict(person=ids[person],kind=kind,start=start,end=end,
                returned=returned,off_duty=off,status=status,destination='合成事项'+key),effective=returned or '2025-01-01')
        for key,mode,floor in [('detail','床位明细','1'),('quantity','数量台账','2'),('disabled','数量台账','3')]:
            add('wards',key,dict(name='合成病区'+key,building='合成医疗楼',floor=floor,count_mode=mode,status='启用'))
        for index,dep in enumerate(['a','child','__mobile__'],1):
            add('beds','bed'+str(index),dict(number=f'00{index}',ward=ids['detail'],department=ids.get(dep,dep)))
        add('allocations','ignoredQuantity',dict(ward=ids['detail'],department=ids['a'],count=99))
        add('beds','ignoredDetail',dict(number='009',ward=ids['quantity'],department=ids['b']))
        for key,ward,dep,count in [('qtyA','quantity','a',4),('qtyB','quantity','b',2),
                ('qtyMobile','quantity','__mobile__',1),('qtyOther','quantity','functional',2),
                ('qtyDisabled','disabled','a',7)]:
            add('allocations',key,dict(ward=ids[ward],department=ids.get(dep,dep),count=count))
        add('settings','setting',dict(name='合成核定',approved_beds=10))
        for key,dep,phone in [('contactA','a','0012'),('contactB','b','0034')]:
            add('contacts',key,dict(name='合成值班室'+key,kind='公用',department=ids[dep],short_phone=phone,status='启用'))
        # Synthetic legacy inconsistency: current validation prohibits active allocations
        # referencing a disabled ward. D1 must still protect readers of such old data.
        with store.connect() as c:
            row=c.execute("SELECT seq,payload FROM versions WHERE entity='wards' AND id=?",(ids['disabled'],)).fetchone()
            data=json.loads(row['payload']);data['status']='停用'
            c.execute('UPDATE versions SET payload=? WHERE seq=?',(json.dumps(data,ensure_ascii=False),row['seq']))
        records=[]
        def item(key,kind,at,status='进行中',**extra):
            records.append(dict(id='O-'+key,kind=kind,title='合成'+key,date=at,status=status,
                priority='中',content='仅限合成基线',owner='合成经办甲',department=ids['a'],**extra))
        item('overdue','tasks','2026-11-15')
        item('today','tasks','2026-11-16')
        item('weekend','tasks','2026-11-22')
        item('nextweek','tasks','2026-11-23')
        item('done','tasks','2026-10-30','已完成',completed_at='2026-11-01T00:00:00')
        item('oldDone','tasks','2026-11-01','已完成')
        item('collectionA','collections','2026-11-15',targets=[ids['a'],ids['b'],ids['child']],received={ids['a']:'2026-11-15T12:00:00'})
        item('collectionB','collections','2026-11-16',targets=[ids['b']],received={})
        item('meeting','meetings','2026-11-17')
        item('boundarySunday','meetings','2026-12-27')
        item('boundaryYear','tasks','2027-01-01')
        item('yearDone','docs','2026-12-31','已完成',completed_at='2026-12-31T23:59:59')
        item('janDone','records','2027-01-01','已完成',completed_at='2027-01-01T00:00:00',value='0')
        ledger=Office(store)
        ledger.change(dict(action='import',revision=ledger.read()['revision'],backup=dict(version=1,items=records)))
        for content in [b'synthetic version one',b'synthetic version two']:
            ledger.change(dict(action='upload',id='O-today',name='合成通知.txt',reported='2026-11-16',
                file=base64.b64encode(content).decode(),revision=ledger.read()['revision']))
        ledger.change(dict(action='upload',id='O-collectionA',name='合成材料.txt',
            file=base64.b64encode(b'synthetic department material').decode(),revision=ledger.read()['revision']))
        # A legacy department attachment predates the current upload workflow.
        with store.connect() as connection:
            connection.execute('UPDATE office_files SET department=? WHERE item=?',
                               (ids['a'], 'O-collectionA'))
    return store,ids

def main():
    parser=argparse.ArgumentParser();parser.add_argument('--empty',action='store_true');args=parser.parse_args()
    folder=Path(tempfile.mkdtemp(prefix='medical-phase0-fixture-'))
    store,ids=build(folder,empty=args.empty)
    print(json.dumps(dict(path=str(store.path),today=NOW.isoformat(),timezone='+08:00',ids=ids),ensure_ascii=False,indent=2))

if __name__=='__main__':main()

"""Transactional task and finding lifecycle shared by both channels."""
import base64
import binascii
import hashlib
import json
import sqlite3
from . import db, forms, planning
from .planning import dump, text, check_date


SELECT = """SELECT c.*, t.month,t.kind,t.title,t.mode,t.due,t.settings,
             t.population,t.selected, u.name AS worker
             FROM cases c JOIN tasks t ON t.id=c.task LEFT JOIN users u ON u.id=c.inspector """
OPEN = ('assigned','accepted','draft','returned')
REMEDY = ('rectify','replied','verified')
OFFICE = {'preview','publish','template','roster','preset','review','return','rectify',
          'verify','redo','reassign','audit','summary'}
READ = {'catalog','list','detail','preview','template','roster','export','audit','preview_excel','summary'}
COLUMNS = {'inspector','state','result','channel','feedback','request','deadline','response'}


def _require(valid):
    if not valid:
        raise PermissionError('当前账号不能执行此操作')


def _id(num):
    if type(num) is not int or num < 1 or num >= 2**63:
        raise ValueError('无效编号')
    return num


def _scope(u):
    if u['role']=='office':
        return '1',()
    if u['role']=='inspector':
        return 'c.inspector=?',(u['id'],)
    _require(u['role']=='department' and u['dept'])
    return "c.dept=? AND c.state IN ('rectify','replied','verified')",(u['dept'],)


def _visible(con,u,num):
    cond,params=_scope(u)
    row=con.execute(SELECT+' WHERE c.id=? AND '+cond,(_id(num),*params)).fetchone()
    _require(row is not None)
    return dict(row)


def _check(row,body):
    if _id(body.get('revision'))!=row['revision']:
        raise RuntimeError('记录已更新，请刷新并核对最新版本')


def _audit(con,actor,num,action,note=''):
    row=dict(con.execute('SELECT * FROM cases WHERE id=?',(num,)).fetchone())
    con.execute('INSERT INTO history(item,revision,actor,at,action,note,snapshot) VALUES(?,?,?,?,?,?,?)',
                (num,row['revision'],actor,db.now(),action,note,dump(row)))


def _update(con,u,row,action,note='',**changes):
    assert set(changes) <= COLUMNS
    assignment=','.join(f'{key}=?' for key in changes)
    cur=con.execute(f'UPDATE cases SET {assignment},revision=revision+1,updated=? WHERE id=? AND revision=?',
                    (*changes.values(),db.now(),row['id'],row['revision']))
    if cur.rowcount!=1:
        raise RuntimeError('版本冲突，请核对最新记录')
    _audit(con,u['id'],row['id'],action,note)
    return dict(id=row['id'],revision=row['revision']+1)


def _summary(row,u,detail=False):
    item={key:row[key] for key in ('id','task','title','month','kind','mode','ref','dept',
          'event','stage','state','updated','revision','deadline','due')}
    if u['role']=='department':
        if detail:
            item.update(request=row['request'],response=row['response'],feedback=row['feedback'])
        return item
    result=json.loads(row['result'])
    item.update(inspector=row['inspector'],worker=row['worker'],channel=row['channel'],
                nIssues=len(result.get('issues',[])),grade=result.get('grade',''))
    if detail:
        settings=json.loads(row['settings'])
        item.update(result=result,basis=settings['basis'],source=settings['source'],
                    feedback=row['feedback'],request=row['request'],response=row['response'])
    return item


def _list(con,u,b):
    month=text(b.get('month'),7)
    check_date(month+'-01')
    cond,args=_scope(u)
    rows=[_summary(r,u) for r in con.execute(SELECT+' WHERE t.month=? AND '+cond+
           ' ORDER BY c.updated DESC,c.id DESC',(month,*args))]
    result=dict(rows=rows)
    if u['role']=='office':
        result['tasks']=[dict(r) for r in con.execute(
            'SELECT * FROM tasks WHERE month=? ORDER BY id DESC',(month,))]
        for t in result['tasks']:
            t['settings']=json.loads(t['settings'])
        result['presets']=[dict(name=r['name'],data=json.loads(r['data'])) for r in
                           con.execute('SELECT name,data FROM presets ORDER BY name')]
    # Include unresolved prior periods in the work queue without altering the month's counts.
    queue = {'office':('submitted','replied','rectify','returned','assigned','accepted','draft'),
             'inspector':OPEN,'department':('rectify',)}[u['role']]
    placeholders=','.join('?' for _ in queue)
    result['other']=[_summary(r,u) for r in con.execute(
        SELECT+f' WHERE t.month<>? AND c.state IN ({placeholders}) AND '+cond+
        ' ORDER BY t.due,c.id',(month,*queue,*args))]
    return result


def _create(con,u,b):
    plan=planning.plan(con,u,b,forms.catalog())
    if b.get('fingerprint')!=plan['fingerprint']:
        raise RuntimeError('抽样或分派已变化，请重新预览')
    if any(json.loads(r[0])['seed']==plan['settings']['seed'] for r in con.execute(
            "SELECT settings FROM tasks WHERE month=? AND creator=? AND mode=? AND kind=?",
            (plan['month'],u['id'],plan['mode'],plan['kind']))):
        raise RuntimeError('本次预览已派发，请刷新查看任务')
    stamp=db.now()
    try:
        k=con.execute("""INSERT INTO tasks(month,mode,kind,title,due,settings,creator,created,population,selected)
            VALUES(?,?,?,?,?,?,?,?,?,?)""",(plan['month'],plan['mode'],plan['kind'],plan['title'],
            plan['due'],dump(plan['settings']),u['id'],stamp,plan['population'],plan['selected'])).lastrowid
    except sqlite3.IntegrityError:
        raise RuntimeError('该月任务已存在，请刷新') from None
    for r in plan['rows']:
        state=('accepted' if plan['mode']=='direct' else 'assigned') if r.get('inspector') else 'excluded'
        ident=con.execute("""INSERT INTO cases(task,ref,dept,event,stage,inspector,state,updated)
              VALUES(?,?,?,?,?,?,?,?)""",(k,r['ref'],r['dept'],r['event'],r['stage'],r.get('inspector'),state,stamp)).lastrowid
        _audit(con,u['id'],ident, 'direct' if plan['mode']=='direct' else
               'publish' if r.get('inspector') else 'excluded')
    return {'task':k,'selected':plan['selected']}


def _transition(con,u,b,action):
    r=_visible(con,u,b.get('id'))
    _check(r,b)
    state=r['state']
    def must(*states):
        if state not in states:
            raise RuntimeError('当前进度不允许此操作，请刷新')
    if action in ('accept','draft','submit'):
        _require(u['role'] in ('office','inspector') and r['inspector']==u['id'])
        if action=='accept':
            must('assigned')
            return _update(con,u,r,action,state='accepted')
        must('accepted','draft','returned')
        result=forms.validate(r['kind'],b.get('answers'),final=action=='submit')
        return _update(con,u,r,action,state='submitted' if action=='submit' else 'draft',
                       result=dump(result),channel='online')
    if action=='reply':
        _require(u['role']=='department')
        must('rectify')
        response={key:text(b.get(key),1200) for key in ('cause','measures','proof')}
        return _update(con,u,r,action,state='replied',response=dump(response))
    _require(u['role']=='office')
    if action=='reassign':
        must(*OPEN)
        inspector=_id(b.get('inspector'))
        if r['mode']=='direct' or r['inspector']==inspector or not con.execute(
                "SELECT 1 FROM users WHERE active=1 AND role='inspector' AND id=?",(inspector,)).fetchone():
            raise ValueError('请选择其他在用质控员')
        return _update(con,u,r,action,text(b.get('note'),300),state='assigned',inspector=inspector)
    if action in ('return','review','rectify'):
        must('submitted')
        issues=json.loads(r['result']).get('issues')
        note=text(b.get('note',''),1200,optional=action=='review' and not issues)
        if action=='return':
            return _update(con,u,r,action,note,state='returned',feedback=note)
        if action=='review':
            return _update(con,u,r,action,note,state='closed',feedback=note)
        if not con.execute("SELECT 1 FROM users WHERE active=1 AND role='department' AND dept=?",
                           (r['dept'],)).fetchone():
            raise ValueError('请先为责任科室创建或启用对应的科室账号')
        return _update(con,u,r,action,note,state='rectify',request=note,
                       feedback='',deadline=check_date(b.get('deadline')))
    if action in ('redo','verify'):
        must('replied')
        note=text(b.get('note'),1200)
        return _update(con,u,r,action,note,state='verified' if action=='verify' else 'rectify',
                       feedback=note)
    raise ValueError('未知操作')


def _bytes(b):
    raw=b.get('file')
    if not isinstance(raw,str) or len(raw)>7_000_000:
        raise ValueError('请上传 5 MiB 以内的 .xlsx 文件')
    try:
        return base64.b64decode(raw,validate=True)
    except (ValueError,binascii.Error):
        raise ValueError('文件内容无效') from None


def _excel(con,u,b,action):
    from . import exchange
    _require(u['role'] in ('inspector','office'))
    catalog=forms.catalog()
    if action=='summary':
        month=text(b.get('month'),7)
        check_date(month+'-01')
        rows=[_summary(row,u,True) for row in con.execute(SELECT+' WHERE t.month=? ORDER BY t.id,c.id',(month,))]
        empty_tasks=con.execute('SELECT * FROM tasks WHERE month=? AND population=0',(month,))
        return {'file':base64.b64encode(exchange.summary(rows,catalog,month,empty_tasks)).decode()}
    if action=='roster':
        return exchange.roster(_bytes(b))
    if action=='template':
        return {'file':base64.b64encode(exchange.template()).decode()}
    if action=='export':
        ids=b.get('ids')
        if not isinstance(ids,list) or not 1<=len(ids)<=100 or len(set(map(_id,ids)))!=len(ids):
            raise ValueError('每次请选择 1–100 条不同的检查明细')
        records=[]
        recipients=set()
        for key in ids:
            r=_visible(con,u,key)
            if r['state'] not in OPEN:
                raise ValueError('只可导出待检查明细')
            recipients.add(r['inspector'])
            records.append({**r,'inspector':r['worker'],'answers':json.loads(r['result']).get('answers',{})})
        if len(recipients)>1:
            raise ValueError('请按质控员分别导出，防止名单混发')
        return {'file':base64.b64encode(exchange.export(records,catalog)).decode()}
    file=_bytes(b)
    file_digest=hashlib.sha256(file).hexdigest()
    parsed=exchange.parse(file,catalog)
    preview,updates=[],[]
    for incoming in parsed:
        r=_visible(con,u,incoming['id'])
        if any(r[k]!=incoming[k] for k in ('kind','ref','dept','event','stage')):
            raise ValueError('清单与任务不一致，请核对原始派发表')
        info=dict(id=r['id'],ref=r['ref'],event=r['event'],stage=r['stage'],revision=r['revision'],file=file_digest)
        try:
            new=forms.validate(r['kind'],incoming['answers'],final=True)
        except ValueError as e:
            info.update(status='invalid',message=str(e))
        else:
            if json.loads(r['result']).get('answers')==new['answers'] and r['state'] not in OPEN:
                info.update(status='same',message='内容相同，跳过')
            elif r['state'] not in OPEN or r['revision']!=incoming['revision']:
                info.update(status='conflict',message='已有其他版本，请核对后重新导出')
            else:
                info.update(status='ready',message='可提交')
                updates.append((r,new))
        preview.append(info)
    if action=='import_excel':
        if not updates or any(i['status'] not in ('ready','same') for i in preview):
            raise RuntimeError('有冲突、缺项或没有新结果，未写入')
        if b.get('preview')!=preview:
            raise RuntimeError('预览状态已变化，请重新核对')
        for r,new in updates:
            _update(con,u,r,'excel',state='submitted',result=dump(new),channel='excel')
    return preview


def handle(con,user,action,body):
    """Atomic authorization, scope, revision checks, data and audit writes."""
    if not isinstance(body,dict):
        raise ValueError('请求格式有误')
    con.execute('BEGIN' if action in READ else 'BEGIN IMMEDIATE')
    try:
        found=con.execute('SELECT id,role,dept,name,auth_version FROM users WHERE id=? AND active=1',
                          (user['id'],)).fetchone()
        _require(found and found['auth_version']==user.get('auth_version',found['auth_version']))
        u=dict(found)
        if action in OFFICE:
            _require(u['role']=='office')
        result=_dispatch(con,u,action,body)
        con.commit()
        return result
    except Exception:
        con.rollback()
        raise


def _dispatch(con,u,action,b):
    if action=='catalog':
        _require(u['role']!='department')
        return forms.catalog()
    if action=='list':
        return _list(con,u,b)
    if action=='preview':
        return planning.plan(con,u,b,forms.catalog())
    if action=='publish':
        return _create(con,u,b)
    if action=='accept_batch':
        _require(u['role']=='inspector')
        items=b.get('items')
        if not isinstance(items,list) or not 1<=len(items)<=2000 or not all(
                isinstance(item,dict) for item in items):
            raise ValueError('请选择待接收明细')
        return [_transition(con,u,item,'accept') for item in items]
    if action=='preset':
        name=text(b.get('name'),50)
        accounts={r[0] for r in con.execute("SELECT id FROM users WHERE active=1 AND role='inspector'")}
        data=planning.routing(b,accounts)
        try:
            con.execute('INSERT INTO presets(name,data,actor,updated) VALUES(?,?,?,?)',
                        (name,dump(data),u['id'],db.now()))
        except sqlite3.IntegrityError:
            raise ValueError('名称已使用，请为新分工另取名称') from None
        return {'name':name}
    if action=='detail':
        return _summary(_visible(con,u,b.get('id')),u,True)
    if action=='audit':
        _visible(con,u,b.get('id'))
        return [dict(r) for r in con.execute("""SELECT h.at,h.action,h.note,h.revision,u.name
                     FROM history h JOIN users u ON u.id=h.actor WHERE h.item=? ORDER BY revision""",(b['id'],))]
    if action in ('template','roster','export','preview_excel','import_excel','summary'):
        return _excel(con,u,b,action)
    return _transition(con,u,b,action)

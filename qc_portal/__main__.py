"""Manage an isolated QC instance. All commands require an explicit data directory."""
import argparse
from contextlib import closing
from datetime import date, timedelta
from getpass import getpass
from pathlib import Path
import os
import sys
import tempfile
import webbrowser

from . import auth, db, server, workflow, forms


def seed(path, password, month=None):
    """Synthetic trial only, never called for a persistent instance."""
    db.initialize(path)
    month = month or date.today().isoformat()[:7]
    date0 = date.fromisoformat(month+'-01')
    with closing(db.connect(path)) as con:
        office = {'id': auth.bootstrap(con,'office','医务科演示',password)}
        reviewers = [auth._insert(con,dict(username=name,password=password,role='inspector',name=label))
                     for name,label in [('qc1','质控员甲'),('qc2','质控员乙')]]
        auth._insert(con,dict(username='dept',name='科室演示',dept='康复一科',role='department',
                              password=password))
        def run(user,action,**data):
            return workflow.handle(con,user,action,data)
        for idx,kind in enumerate(('blood','critical','archive','surgery')):
            data = dict(month=month,mode='monthly',kind=kind,method='mixed',inspectors=reviewers,
                        due=(date0+timedelta(days=23+idx)).isoformat(),source='合成演示清单',
                        fixed={'康复一科':reviewers[0]},rate='50',rows=[
                            dict(ref=f'QC-{idx+1}{j:03}',dept='康复一科' if j%2==0 else '康复二科',
                                 stage='运行' if j==6 and kind!='archive' else '归档',
                                 event=f'记录 {j+1:02}') for j in range(8)])
            plan = run(office,'preview',**data)
            run(office,'publish',**data,seed=plan['settings']['seed'],fingerprint=plan['fingerprint'])
        for i,r in enumerate(con.execute("SELECT * FROM cases WHERE task=1 AND dept='康复一科'").fetchall()):
            if i==3:
                break
            key=r['id']
            user={'id':r['inspector']}
            run(user,'accept',id=key,revision=1)
            answers={f['key']:dict(status='pass') for f in forms.catalog()['blood']['fields']}
            field=next(iter(answers))
            answers[field]=dict(status='fail',note='合成示例，未见相应记录')
            run(user,'submit',id=key,revision=2,answers=answers)
            if i==0:
                run(office,'rectify',id=key,revision=3,note='核查知情同意记录，回报原因与改进措施',
                    deadline=(date0+timedelta(days=26)).isoformat())


def serve(path, port, origin=None, launch=False):
    with server.make_server(path,port=port,origin=origin) as http:
        print(f'质控工作台  {http.origin}   按 Ctrl+C 停止',flush=True)
        if launch:
            webbrowser.open(http.origin)
        http.serve_forever()


def restore(source, directory, password):
    """Recover into a new instance, never resurrect a disabled user's old login."""
    if directory.exists():
        raise ValueError('请为恢复指定新目录')
    directory.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=directory.parent) as temp:
        recovered=Path(temp)/db.FILE
        db.snapshot(source,recovered)
        with closing(db.connect(recovered)) as con:
            con.execute('BEGIN IMMEDIATE')
            first=con.execute("SELECT id,username FROM users WHERE role='office' ORDER BY id LIMIT 1").fetchone()
            if not first:
                raise ValueError('备份缺少医务科管理员')
            con.execute('UPDATE users SET active=0,auth_version=auth_version+1,salt=randomblob(16),digest=randomblob(32)')
            auth._set_password(con,first['id'],password)
            con.execute('UPDATE users SET active=1 WHERE id=?',(first['id'],))
            auth._event(con,first['id'],'restore',first['id'])
            con.commit()
        directory.mkdir(mode=0o700)
        os.link(recovered,directory/db.FILE)
    return first['username']


def main():
    parser=argparse.ArgumentParser(description='病历质控协作端')
    parser.add_argument('command',choices=['demo','init','serve','backup','restore'])
    parser.add_argument('--directory',type=Path,help='独立质控数据目录，恢复时须使用新目录')
    parser.add_argument('--origin',help='院内 HTTPS 网关的完整来源')
    parser.add_argument('--port',type=int,default=0)
    parser.add_argument('--file',type=Path,help='质控专用快照文件')
    parser.add_argument('--open',action='store_true')
    args=parser.parse_args()
    if args.command=='demo':
        if args.directory or args.origin:
            parser.error('演示仅支持本机临时目录')
        with tempfile.TemporaryDirectory(prefix='qc-demo-') as work:
            path=Path(work)/db.FILE
            print('仅合成演示 · 本次专用账号 office、qc1、qc2、dept。关闭进程即清理。')
            password=getpass('请为四个演示账号设置同一临时密码，至少 12 位，勿复用真实密码：')
            seed(path,password)
            serve(path,args.port,launch=args.open)
        return
    if not args.directory or args.directory.is_symlink():
        parser.error('请用 --directory 指定独立质控目录')
    path=args.directory/db.FILE
    if path.is_symlink():
        parser.error('不可使用符号链接')
    if args.command=='init':
        password=getpass('设置首位医务科账号 office 的密码，至少 12 位：')
        if password!=getpass('再次输入：'):
            parser.error('两次输入不一致')
        db.initialize(path)
        with closing(db.connect(path)) as con:
            auth.bootstrap(con,'office','医务科',password)
        print('已创建 office。请登录后为质控员、科室分别建立账号。')
    elif args.command in ('backup','restore'):
        if not args.file or args.file.suffix!='.sqlite3' or args.file.name=='medical.sqlite3':
            parser.error('请使用独立命名的 .sqlite3 质控快照')
        if args.command=='restore' and args.directory.exists():
            parser.error('恢复须指定未使用的新目录')
        if args.command=='backup':
            db.snapshot(path,args.file)
        else:
            password=getpass('恢复后首位医务科管理员的新密码：')
            if password!=getpass('再次输入：'):
                parser.error('两次输入不一致')
            name=restore(args.file,args.directory,password)
            print('恢复管理员账号',name,'。其余用户已停用，核实身份后请先重置密码再启用。')
        print('质控专用快照完整性已核对。')
    else:
        if not path.is_file():
            parser.error('请先 init 初始化专用目录')
        db.initialize(path)
        serve(path,args.port,args.origin,args.open)


if __name__=='__main__':
    if os.name=='posix':
        os.umask(0o077)
    try:
        main()
    except KeyboardInterrupt:
        pass
    except (ValueError,OSError) as exc:
        sys.exit(str(exc))

"""Development-only boundaries. A test suggestion never changes the protected suite."""
from fnmatch import fnmatchcase
from pathlib import PurePosixPath
from unicodedata import normalize


def key(name):
    # Treat the common macOS and Windows aliases as one resource on every platform.
    return normalize('NFC', name).casefold()


# Only writers of a shared contract exclude one another. Its consumers can still work.
# name: (contract sources, affected areas, existing verification groups)
CONTRACTS = {
    'navigation': (('medical_admin/static/index.html', 'medical_admin/static/workspaces.js',
                    'medical_admin/static/app.js'),
                   ('导航与离开保护', '各工作区'), ('lifecycle',)),
    'schema': (('medical_admin/db.py', 'medical_admin/schema.py', 'medical_admin/migrations.py'),
               ('数据结构', '迁移与恢复', '各业务模块'), ('modules', 'all')),
    'assets': (('medical_admin/modules.py', 'tools/package_static.py'),
               ('资源路由', '主站与离线包'), ('lifecycle', 'package')),
    'quality-form': (('qc_portal/forms.py', 'qc_portal/exchange.py', 'qc_portal/jiangsu.json',
                      'qc_portal/static/forms.js', 'qc_portal/planning.py'),
                     ('质控表单与交换', '主工作台', '独立协作端'), ('modules', 'lifecycle', 'all')),
    'http': (('medical_admin/server.py',), ('请求接口', '各工作区'), ('all',)),
    'style': (('medical_admin/static/style.css',), ('公共组件', '各工作区'), ('lifecycle',)),
}

# Consumers have an impact without taking a lock on every dependency.
AREAS = (
    (('medical_admin/quality*.py', 'medical_admin/static/quality*', 'tests/*quality*'),
     '病历质控', ('modules', 'lifecycle')),
    (('qc_portal/*', 'tests/*qc_*', 'tests/*vte_exchange*'), '独立协作端', ('all',)),
    (('medical_admin/office.py', 'medical_admin/static/office*', 'medical_admin/brief.py',
      'tests/*office*', 'tests/*training*', 'tests/*consultation*'), '办公、培训与会诊', ('lifecycle', 'all')),
    (('medical_admin/technology.py', 'medical_admin/static/technology*', 'tests/*technology*'),
     '医疗技术', ('modules', 'all')),
    (('medical_admin/metrics.py', 'medical_admin/static/contacts*', 'tests/*person*',
      'tests/*department*', 'tests/*bed*', 'tests/*contact*'), '人员与科室资源', ('all',)),
    (('medical_admin/backup.py', 'medical_admin/excel.py', 'medical_admin/static/data-tools.js',
      'tests/*backup*', 'tests/*migration*'), '数据管理与恢复', ('modules', 'lifecycle')),
    (('scripts/*', 'tests/*packag*', 'tests/*build*'), '离线交付', ('package',)),
    (('tools/coordination.py', 'tools/impact.py', 'tools/dev_check.py', 'tools/verify.py',
      'tests/test_coordination*.py', 'tests/test_dev_check.py', 'tests/test_verification.py',
      'agents.md', 'docs/development.md', 'docs/coordination.md'), '开发协作', ('coordination',)),
)


def impact(paths, interfaces=()):
    contracts = set(interfaces)
    if contracts - CONTRACTS.keys():
        raise ValueError('未知共享接口，请核对接口名')
    areas, groups = set(), set()
    for path in paths:
        name = key(path)
        matched = False
        for contract, (sources, _, _) in CONTRACTS.items():
            if name in sources:
                matched = True
                contracts.add(contract)
        for patterns, area, affected in AREAS:
            if any(fnmatchcase(name, pattern) for pattern in patterns):
                matched = True
                areas.add(area)
                groups.update(affected)
        if not matched:
            if name.startswith(('docs/', '.agents/')) or PurePosixPath(name).suffix == '.md':
                areas.add('文档与引用')
            else:
                areas.add('需人工核对影响')
                groups.add('all')
    for contract in contracts:
        _, affected, checks = CONTRACTS[contract]
        areas.update(affected)
        groups.update(checks)
    return dict(interfaces=sorted(contracts), areas=sorted(areas), groups=sorted(groups))

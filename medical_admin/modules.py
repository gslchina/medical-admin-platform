"""Desktop module and resource declarations shared by HTTP, builds and package probes."""
from typing import NamedTuple


class Workspace(NamedTuple):
    entry: str
    resources: tuple[str, ...] = ()


WORKSPACES = {
    'technology': Workspace('technology.js'),
    'quality': Workspace('quality.js', ('quality-ui.js', 'quality-dispatch.js', 'quality.css')),
    'data': Workspace('data-tools.js'),
}
ENTRY_POINTS = {key: '/' + spec.entry for key, spec in WORKSPACES.items()}

# Never expose the authenticated shell or the shared data file as a public URL.
SHELL = ('app.js', 'style.css', 'workspaces.js', 'workspaces.css', 'office.js', 'office.css',
         'contacts.js', 'contacts.css', 'login.js', 'login.css', 'search.js', 'pinyin-pro.js',
         'images/login-hero.png', 'personnel-portraits.png')
PUBLIC = SHELL + tuple(name for module in WORKSPACES.values() for name in (module.entry, *module.resources))
STATIC_FILES = ('index.html', 'login.html', 'pinyin-pro.LICENSE.txt', *PUBLIC)
REVIEW_ONLY = ('styleguide.html', 'styleguide.js', 'styleguide.css')
SHARED_ROUTES = {'/quality-forms.js': 'qc_portal/static/forms.js',
                 '/quality-forms.css': 'qc_portal/static/forms.css'}
SHARED_DATA = ('qc_portal/jiangsu.json', *SHARED_ROUTES.values())
SHARED_CODE = ('qc_portal/__init__.py', 'qc_portal/forms.py', 'qc_portal/planning.py',
               'qc_portal/exchange.py')
PACKAGED_ASSETS = tuple('medical_admin/static/' + name for name in STATIC_FILES) + SHARED_DATA
STATIC_ROUTES = {'/' + name: 'medical_admin/static/' + name for name in PUBLIC}
STATIC_ROUTES.update(SHARED_ROUTES)
STATIC_ROUTES['/theme.css'] = STATIC_ROUTES['/style.css']
REVIEW_ROUTES = {'/' + name: 'medical_admin/static/' + name for name in REVIEW_ONLY}
MIME = {'.html': 'text/html; charset=utf-8', '.js': 'text/javascript; charset=utf-8',
        '.css': 'text/css; charset=utf-8', '.png': 'image/png'}

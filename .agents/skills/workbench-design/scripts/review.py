"""Offline design review of selected workbench entry pages, in a fresh Chrome profile."""
import argparse
import base64
from contextlib import chdir
from hashlib import sha256
from html import escape
from io import BytesIO
import json
import math
import os
from pathlib import Path
import re
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[4]
sys.path[:0] = [str(ROOT), str(ROOT / 'tests'), str(ROOT / 'tools')]
from make_fixture_db import build
from phase0_support import NOW, ZONE, fixed_clock, login, ready, synthetic_server
from run_phase0 import install_guard

# §3.7, §8 and the four first screens in browser_workbench_navigation.
SIZES = ((1920, 1080), (1440, 900), (1280, 720), (1024, 768))
# Match the live navigation key and wait for the module's content, not just a new URL.
PAGES = {
    'login': '#login-submit',
    'dashboard': '.workspace-stats .stat',
    'office': '#office-calendar',
    'people': '#list-table [data-personnel-table]',
    'training': '#training-list',
    'consultations': '#consult-list',
    'technology': '#technology-workspace .mt-metrics',
    'quality': '#quality-workspace .mq-metric',
    'departments': '#department-directory',
    'beds': '.ward-workspace',
    'contacts': '#list-table',
    'data': '[data-import="people"]',
    'styleguide': '[data-sample-drawer]',
}
PREFIX = 'workbench-design-'
PROBE = """selector => {
    const root = document.documentElement;
    const visible = [...document.querySelectorAll(selector)].some(el => {
        const box = el.getBoundingClientRect();
        return box.width > 0 && box.height > 0 &&
            el.checkVisibility({checkOpacity:true, checkVisibilityCSS:true});
    });
    const active = [...document.querySelectorAll('#nav a[aria-current="page"]')];
    // Wrapping can be intentional. Surface it for review without failing a layout.
    const hints = [];
    for (const [id, label] of [['page-title','页面标题'], ['workspace-title','工作区标题']]) {
        const title = document.getElementById(id);
        if (!title || !title.getClientRects().length) continue;
        const range = document.createRange();
        range.selectNodeContents(title);
        const lines = new Set([...range.getClientRects()].filter(r => r.width).map(r => Math.round(r.top)));
        if (lines.size > 1) hints.push(label + '分成 ' + lines.size + ' 行，核对留白与操作区');
    }
    const metrics = [...document.querySelectorAll('.workspace-stats .metric-content > strong')];
    const split = metrics.some(el => {
        const unit = el.querySelector('small');
        if (!unit || !el.firstChild) return true;
        const range = document.createRange();
        range.selectNodeContents(el.firstChild);
        const num = range.getBoundingClientRect(), u = unit.getBoundingClientRect();
        return !u.width || !num.width || u.top >= num.bottom || u.bottom <= num.top;
    });
    return {
        css: [innerWidth, innerHeight], dpr: devicePixelRatio, scale: visualViewport.scale,
        overflow: Math.max(0, root.scrollWidth - root.clientWidth),
        height: root.scrollHeight, visible, hints, active: active.map(a => a.dataset.section),
        metrics: metrics.length, split, fourDigits: metrics.some(el => /[0-9]{4}/.test(el.textContent))
    };
}"""


def issues(name, size, zoom, state, stress):
    problems = []
    if (state['css'] != [n // zoom for n in size] or state['dpr'] != zoom or state['zoom'] != zoom
            or state['scale'] != 1):
        problems.append('缩放或视口未生效')
    if state['overflow']:
        problems.append(f"整页横溢 {state['overflow']}px")
    if not state['visible']:
        problems.append('入口主内容未显示')
    if name not in ('login', 'styleguide') and state['active'] != [name]:
        problems.append('导航选中与入口不符')
    if name == 'dashboard':
        if state['metrics'] != 5 or state['split']:
            problems.append('五项指标缺失或数字与单位分行')
        if stress and not state['fourDigits']:
            problems.append('未呈现四位人数')
    return problems


def fixture(folder, stress):
    # The historical fixture intentionally has a disabled ward. Never edit it.
    store, _ = build(folder, empty=stress)
    if stress:
        department = store.apply([dict(
            entity='departments', effective='2025-01-01',
            data=dict(name='合成心血管与呼吸系统疾病多学科联合诊疗中心', category='临床', status='启用')
        )])['ids'][0]
        store.apply([dict(entity='people', effective='2025-01-01', data=dict(
            employee_no=f'00{i:04}', name=f'合成医生{i:04}', category='医生',
            department=department, status='在职', grade='正高')) for i in range(1000)])
    return store


def open_page(page, origin, name):
    if name == 'styleguide':
        page.goto(origin + '/styleguide.html')
    elif name != 'login':
        link = page.locator(f'#nav a[data-section="{name}"]')
        page.goto(origin + '/' + link.get_attribute('href'))
        page.wait_for_function("""key =>
            document.querySelector('#nav a[aria-current="page"]')?.dataset.section === key""", arg=name)
    page.locator(PAGES[name]).first.wait_for(state='attached')
    if name == 'office':
        page.locator('.office-kpi').first.wait_for()
    ready(page)


def screenshots(page, cdp, out, key, size, state):
    from PIL import Image

    metrics = cdp.send('Page.getLayoutMetrics')
    state['zoom'] = metrics['cssVisualViewport']['zoom']
    # Playwright full_page clips in CSS pixels. Chrome's capture clip uses device-independent
    # pixels, so using CSS dimensions at 200% silently loses the bottom and right halves.
    bounds = metrics['contentSize']
    whole = (bounds['width'], bounds['height'])
    state['pixels'] = list(whole)

    def save(suffix, data, expected):
        with Image.open(BytesIO(data)) as image:
            if image.size != expected:
                raise ValueError(f'{key} 截图尺寸 {image.size} 与实际 {expected} 不符')
            image.verify()
        (out / (key + suffix)).write_bytes(data)

    save('.png', page.screenshot(animations='disabled'), size)
    if whole[0] > size[0] or whole[1] > size[1]:
        result = cdp.send('Page.captureScreenshot', dict(
            format='png', captureBeyondViewport=True, clip=dict(bounds, scale=1)))
        save('-full.png', base64.b64decode(result['data']), whole)
        return True
    return False


def capture(context, origin, zoom, config, out, rows):
    errors = []

    def offline(route):
        if route.request.url.startswith(origin + '/'):
            route.continue_()
        else:
            errors.append('已拦截外部请求')
            route.abort()

    context.route('**/*', offline)
    page = context.pages[0]
    cdp = context.new_cdp_session(page)
    page.on('pageerror', lambda _: errors.append('页面脚本错误'))
    page.set_default_timeout(10000)
    page.clock.set_fixed_time(NOW)
    page.goto(origin)
    # Log in once at the widest size, including when loading only one compact page.
    for name in config['pages']:
        page.set_viewport_size(dict(width=SIZES[0][0], height=SIZES[0][1]))
        if name not in ('login', 'styleguide') and not page.locator('#nav a').count():
            login(page)
        open_page(page, origin, name)
        for w, h in SIZES:
            page.set_viewport_size(dict(width=w, height=h))
            page.evaluate('window.scrollTo(0, 0)')
            ready(page)
            page.evaluate('() => new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)))')
            state = page.evaluate(PROBE, PAGES[name])
            key = f'{name}-{w}-{zoom * 100}'
            full = screenshots(page, cdp, out, key, (w, h), state)
            findings = issues(name, (w, h), zoom, state, config['stress']) + errors
            errors.clear()
            rows.append(dict(key=key, size=[w, h], zoom=zoom, page=name, full=full,
                             state=state, issues=findings))
            if findings:
                print(key, *findings, flush=True)
            if state['hints']:
                print(key, '目检', *state['hints'], flush=True)
        print(name, f'{zoom * 100}%', flush=True)


def run(folder, out, config, rows):
    from playwright.sync_api import sync_playwright

    with fixed_clock(), synthetic_server(fixture(folder / 'data', config['stress'])) as (_, origin), \
            sync_playwright() as pw:
        for zoom in (1, 2):
            profile = folder / f'chrome-{zoom}'
            pref = profile / 'Default' / 'Preferences'
            pref.parent.mkdir(parents=True)
            # Chrome's default page zoom level is logarithmic. Leave device emulation unchanged.
            prefs = {'partition': {'default_zoom_level': {'x': math.log(zoom, 1.2)}}}
            pref.write_text(json.dumps(prefs), encoding='utf-8')
            with pw.chromium.launch_persistent_context(
                profile, executable_path=os.environ.get('CHROMIUM_PATH'), headless=True,
                viewport=dict(width=SIZES[0][0], height=SIZES[0][1]), service_workers='block',
                timezone_id=ZONE, locale='zh-CN', reduced_motion='reduce',
            ) as context:
                config['browser'] = context.browser.version
                capture(context, origin, zoom, config, out, rows)


def pictures(row):
    yield row['key'] + '.png'
    if row['full']:
        yield row['key'] + '-full.png'


def previous(temp, name, config, rows):
    # Only accept the basename of a sibling report generated by this tool.
    if not re.fullmatch(PREFIX + r'[a-z0-9_]{8}', name):
        raise ValueError('请传入首轮输出的目录名')
    folder = temp / name
    manifest = folder / 'report.json'
    if folder.is_symlink() or manifest.is_symlink() or not manifest.is_file():
        raise ValueError('对照目录或清单不可用')
    old = json.loads(manifest.read_text(encoding='utf-8'))
    if (old['config'] != config or not old['complete']
            or [r['key'] for r in old['rows']] != [r['key'] for r in rows]):
        raise ValueError('对照条件不同或上一轮不完整')
    for row, prior in zip(rows, old['rows']):
        if any(row['state'][k] != prior['state'][k] for k in ('css', 'dpr', 'zoom', 'scale')):
            raise ValueError('两次实际视口或倍率不一致')
        for filename in pictures(prior):
            p = folder / filename
            if p.is_symlink() or not p.is_file() or sha256(p.read_bytes()).hexdigest() != old['images'][filename]:
                raise ValueError('对照截图缺失或已变更')
    return old['rows']


def gallery(rows, before, old):
    title = '医务工作台 · 合成界面复核'
    parts = [f'<!doctype html><html lang="zh-CN"><meta charset="utf-8"><title>{title}</title>',
             '<style>body{margin:2vw;font:16px system-ui}section{display:flex;gap:1rem}'
             'figure{margin:0;flex:1;min-width:0}img{width:100%;outline:1px solid lightgray}'
             'figcaption{padding:.5rem 0}h2{margin:2rem 0 0;font-size:1.1rem}</style>',
             f'<h1>{title}</h1><p>{NOW.date()} · 点击首屏看整页。检查首屏主次、对齐与实际办理路径，自动结果仅供定位。</p>']
    for i, row in enumerate(rows):
        w, h = row['size']
        parts.append(f"<h2>{row['page']} · {w} × {h} · {row['zoom'] * 100}%</h2><section>")
        columns = [('本次', '', row)]
        if old:
            columns.insert(0, ('改前', f'../{before}/', old[i]))
        for label, base, item in columns:
            src = base + row['key']
            href = src + ('-full.png' if item['full'] else '.png')
            result = escape('、'.join(item['issues']) or '自动项通过')
            if item['state']['hints']:
                result += ' · 目检 ' + escape('、'.join(item['state']['hints']))
            parts.append(f'<figure><figcaption>{label} · {result}</figcaption><a href="{href}">'
                         f'<img loading="lazy" src="{src}.png" alt="{label} {row["key"]}"></a></figure>')
        parts.append('</section>')
    return '\n'.join(parts) + '</html>\n'


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('pages', nargs='+', choices=[*PAGES, 'all'], help='主工作台入口，可选多个')
    parser.add_argument('--stress', action='store_true', help='长科室名、1000 名合成人员，独立空库')
    parser.add_argument('--before', help='同条件上一轮输出的目录名，不接受任意路径')
    args = parser.parse_args()
    pages = [p for p in PAGES if 'all' in args.pages or p in args.pages]
    config = dict(pages=pages, stress=args.stress, clock=NOW.isoformat(), platform=sys.platform,
                  fixture=sha256((ROOT / 'tools/make_fixture_db.py').read_bytes()).hexdigest(),
                  script=sha256(Path(__file__).read_bytes()).hexdigest())
    temp = Path(tempfile.gettempdir()).resolve()
    out = Path(tempfile.mkdtemp(prefix=PREFIX, dir=temp))
    print(out, flush=True)
    report = dict(config=config, rows=[], complete=False)
    rows = report['rows']
    try:
        # Guard all private I/O. Keep relative paths (including temporary cleanup) in the sandbox.
        with tempfile.TemporaryDirectory() as root, chdir(root), tempfile.TemporaryDirectory(dir=root) as work:
            install_guard(root)
            run(Path(work), out, config, rows)
        report['images'] = {f: sha256((out / f).read_bytes()).hexdigest()
                            for row in rows for f in pictures(row)}
        old = previous(temp, args.before, config, rows) if args.before else None
        (out / 'index.html').write_text(gallery(rows, args.before, old), encoding='utf-8')
        report.update(complete=True, before=args.before)
    except Exception as error:
        report['error'] = type(error).__name__
        print('检查未完成', error, file=sys.stderr)
        return 2
    finally:
        (out / 'report.json').write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
    failed = sum(bool(row['issues']) for row in rows)
    print(f'共 {len(rows)} 个场景，异常 {failed} 个。请看 {out / "index.html"}')
    print(f'下次对照使用 --before {out.name}')
    return int(bool(failed))


if __name__ == '__main__':
    sys.exit(main())

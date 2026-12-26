"""In-memory XLSX interchange. Permissions, revisions and final grading stay on the server."""
import hashlib
import json
import re
from collections import Counter, defaultdict
from contextlib import contextmanager
from datetime import date, datetime
from io import BytesIO
from itertools import groupby
from xml.parsers import expat
from zipfile import ZipFile

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Protection, Side
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.datavalidation import DataValidation
from .planning import record_stage


MAX_TASKS = 100
MAX_ROSTER = 2000
MAX_BYTES = 5 * 1024 * 1024
MAX_EXPANDED = 32 * 1024 * 1024
VERSION = 'QC-XLSX-1'
TASK_COLUMNS = ('明细号', '任务', '月份', '病历编号', '科室', '事件编号', '质控员',
                '截止日期', '病历阶段与检查项目', '版本', '类型代码')
ITEM_COLUMNS = ('明细号', '病历编号', '事件编号', '逐项核查内容', '检查依据',
                '判定', '数量或分值', '缺陷说明及证据位置', '条目代码')
_RUNNING_COLUMNS = ITEM_COLUMNS[:6] + ('数量/分值/条号',) + ITEM_COLUMNS[7:]
_RUNNING_SUFFIX = ' · 80 条与时限'
_OLD_LAST_ROW = 6 + MAX_TASKS * 80
STATUS = {'pass': '符合', 'fail': '缺陷', 'na': '不适用', 'pending': '待核'}
CHOICES = {v: k for k, v in STATUS.items()}
_PHYSICIAN = '主治医师工号'
_PART = re.compile(
    r'\[Content_Types\]\.xml|_rels/\.rels|docProps/(?:app|core|custom)\.xml|'
    r'xl/(?:_rels/workbook\.xml\.rels|(?:workbook|styles|sharedStrings|theme/theme\d+|'
    r'worksheets/sheet\d+)\.xml)')


class _Invalid(ValueError):
    """Safe validation message without user cell values."""


def _preflight(data, last_row=_OLD_LAST_ROW):
    """Bound memory before openpyxl opens styles and shared strings. Never extract files."""
    if not isinstance(data, bytes) or not data or len(data) > MAX_BYTES:
        raise _Invalid('请选择不超过 5 MB 的 .xlsx 工作簿')
    with ZipFile(BytesIO(data)) as package:
        parts = package.infolist()
        if (len(parts) > 32 or len({p.filename for p in parts}) != len(parts)
                or sum(p.file_size for p in parts) > MAX_EXPANDED):
            raise _Invalid('工作簿内容过大或重复，请分批导入')
        nodes = 0

        def reject(*_):
            raise _Invalid('只支持无公式、无宏、无外部链接的普通 .xlsx 工作簿')

        def element(name, attrs):
            nonlocal nodes
            tag = name.rsplit('}', 1)[-1]
            nodes += 1
            if nodes > 450000:
                raise _Invalid('工作簿结构过大，请分批导入')
            if tag in ('f', 'externalReference', 'hyperlink', 'oleObject', 'control'):
                reject()
            if tag == 'Relationship' and attrs.get('TargetMode', 'Internal') != 'Internal':
                reject()
            if tag == 'definedName' and attrs.get('name') not in (
                    '_xlnm.Print_Area', '_xlnm.Print_Titles', '_xlnm._FilterDatabase'):
                reject()
            if 'macro' in attrs.get('ContentType', '').lower():
                reject()
            if tag == 'row' and not 1 <= int(attrs.get('r', 0)) <= last_row:
                raise _Invalid('行数超出模板范围')
            if tag == 'c':
                addr = attrs.get('r', '')
                if not re.fullmatch(r'[A-L][1-9][0-9]{0,4}', addr) or int(addr[1:]) > last_row:
                    raise _Invalid('单元格超出模板范围')

        for part in parts:
            if (not _PART.fullmatch(part.filename) or part.flag_bits & 1
                    or part.compress_type not in (0, 8)):
                reject()
            parser = expat.ParserCreate(namespace_separator='}')
            parser.StartDoctypeDeclHandler = reject
            parser.StartElementHandler = element
            with package.open(part) as stream:
                parser.ParseFile(stream)


@contextmanager
def _open(data, last_row=_OLD_LAST_ROW):
    # Convert parser exceptions to safe, actionable errors at the upload boundary.
    try:
        _preflight(data, last_row)
        book = load_workbook(BytesIO(data), read_only=True, keep_links=False, data_only=False)
        try:
            if any(sheet.sheet_state != 'visible' for sheet in book):
                raise _Invalid('不支持隐藏的工作表')
            yield book
        finally:
            book.close()
    except _Invalid:
        raise
    except Exception as exc:
        raise _Invalid('无法读取工作簿，请检查格式并使用原始 .xlsx 模板') from exc


def _rows(sheet, width, limit, *, text_header=None):
    # Ignore declared dimensions. Some exporters set them to A1 even for a full table.
    sheet.reset_dimensions()
    text_column = None
    for n, row in enumerate(sheet.iter_rows(), 1):
        if n > limit or len(row) > width:
            raise _Invalid('工作簿行列超限，请核对模板或分批导入')
        values = []
        for col, cell in enumerate(row):
            if cell.data_type in ('e', 'f', 'b'):
                raise _Invalid(f'第 {n} 行含错误或非文本内容')
            value = cell.value
            if n == 1 and text_header and str(value).strip() == text_header:
                text_column = col
            if col == text_column and value is not None and not isinstance(value, str):
                raise _Invalid(f'名单第 {n} 行{text_header}请按文本填写，保留前导零')
            if isinstance(value, datetime):
                value = value.date()
            if isinstance(value, date):
                value = value.isoformat()
            if type(value) is int and re.fullmatch('0{2,32}', cell.number_format or ''):
                value = str(value).zfill(len(cell.number_format))
            values.append('' if value is None else value)
        yield n, values + [''] * (width - len(values))


def _cell(sheet, row, col, value, *, header=False, editable=False, center=False, title=False):
    cell = sheet.cell(row, col, value)
    # Never allow openpyxl to interpret literal notes or labels as formulas/errors.
    if isinstance(value, str):
        cell.data_type = 's'
        # Keep identifiers as literal text. Some previewers also need an explicit
        # width mask to avoid dropping leading zeroes from all-digit text.
        cell.number_format = '0' * len(value) if re.fullmatch(r'0[0-9]{1,14}', value) and not editable else '@'
    if isinstance(value, date):
        cell.number_format = 'yyyy-mm-dd'
    cell.font = Font(name='Helvetica Neue', size=14 if title else 10,
                     bold=header or title, color='FFFFFF' if header else '233B50')
    cell.alignment = Alignment(vertical='center', horizontal='center' if header or center else 'left',
                               wrap_text=row >= 6)
    if row == 2:
        cell.border = Border(bottom=Side(style='thin', color='AFC6D4'))
    if header or editable or (row > 6 and row % 2 == 0):
        color = '233B50' if header else 'FFF2CC' if editable else 'EDF5F8'
        cell.fill = PatternFill('solid', fgColor=color)
    if editable:
        cell.protection = Protection(locked=False)
    return cell


def _sheet(book, name, title, hint, headings, widths, visible):
    sheet = book.create_sheet(name)
    sheet.sheet_view.showGridLines = False
    for i, size in enumerate(widths, 2):
        dim = sheet.column_dimensions[get_column_letter(i)]
        dim.width = size
        dim.hidden = i > visible
    sheet.column_dimensions['A'].width = 2
    for col in range(2, visible + 1):
        _cell(sheet, 2, col, title if col == 2 else None, title=True)
    sheet.row_dimensions[2].height = 24
    _cell(sheet, 3, 2, name)
    _cell(sheet, 5, 2, hint)
    for col, heading in enumerate(headings, 2):
        _cell(sheet, 6, col, heading, header=True)
    sheet.row_dimensions[6].height = 25
    sheet.freeze_panes = 'D7'
    sheet.print_title_rows = '1:6'
    sheet.sheet_properties.pageSetUpPr.fitToPage = True
    sheet.page_setup.orientation = 'landscape'
    sheet.page_setup.paperSize = sheet.PAPERSIZE_A4
    sheet.page_setup.fitToWidth = 1
    sheet.page_setup.fitToHeight = 0
    sheet.page_margins.left = sheet.page_margins.right = 0.25
    sheet.page_margins.top = sheet.page_margins.bottom = 0.25
    return sheet


def _save(book):
    output = BytesIO()
    book.save(output)
    book.close()
    compressed = output.tell()
    with ZipFile(output) as package:
        if compressed > MAX_BYTES or sum(p.file_size for p in package.infolist()) > MAX_EXPANDED:
            raise ValueError('导出内容过大，请分批导出')
    return output.getvalue()


def template(*, vte=False):
    """A plain, copy/paste-friendly roster with no example or patient rows."""
    book = Workbook()
    sheet = book.active
    sheet.title = '检查名单'
    sheet.freeze_panes = 'A2'
    headings = ('病历编号', '科室', '事件编号', '病历阶段')
    if vte:
        headings += (_PHYSICIAN,)
    for i, label in enumerate(headings, 1):
        _cell(sheet, 1, i, label, header=True)
        column = sheet.column_dimensions[get_column_letter(i)]
        column.width = 28
        column.number_format = '@'
    _validation(sheet, f'D2:D{MAX_ROSTER+1}', '按检查时点选择病历阶段', type='list',
                formula1='"运行,归档"')
    sheet.row_dimensions[1].height = 22
    return _save(book)


_ALIASES = {
    'ref': {'病历编号', '病例编号', '病历标识', '检查编号', '匿名编号', 'ref'},
    'dept': {'科室', '科室名称', '责任科室', '受检科室', 'dept'},
    'event': {'事件编号', '事件号', '事件标识', '例次编号', 'event'},
    'stage': {'病历阶段', 'stage'},
}


def roster(data, *, vte=False):
    """Read only a minimal de-identified roster. Do not guess extra columns."""
    result, seen = [], set()
    with _open(data) as book:
        if len(book.sheetnames) != 1:
            raise _Invalid('名单应仅含一个工作表')
        aliases = {**_ALIASES, 'physician_no': {_PHYSICIAN}} if vte else _ALIASES
        records = _rows(book.active, len(aliases), MAX_ROSTER + 1,
                        text_header=_PHYSICIAN if vte else None)
        _, headings = next(records, (0, []))
        columns = {}
        for i, heading in enumerate(headings):
            if not heading:
                continue
            field = next((k for k, labels in aliases.items() if str(heading).strip() in labels), None)
            if not field or field in columns:
                if vte:
                    raise _Invalid('VTE 名单仅支持病历编号、科室、事件编号、病历阶段和主治医师工号，请勿上传姓名')
                raise _Invalid('名单仅支持病历编号、科室、事件编号和病历阶段，请勿上传身份信息')
            columns[field] = i
        if not {'ref', 'dept'} <= columns.keys():
            raise _Invalid('名单首行需含病历编号和科室，事件编号可选')
        for n, record in records:
            if not any(v != '' for v in record):
                continue
            row = {'event': ''}
            if any(value != '' and i not in columns.values() for i, value in enumerate(record)):
                raise _Invalid(f'名单第 {n} 行含无表头的数据')
            for key, col in columns.items():
                val = record[col]
                if key != 'dept' and type(val) is int and 0 <= val < 10**15:
                    val = str(val)
                if not isinstance(val, str) or len(val) > 100:
                    raise _Invalid(f'名单第 {n} 行格式错误，编号请按文本填写')
                if key == 'physician_no':
                    if not val.strip():
                        continue
                    if re.search(r'[\r\n\t]', val):
                        raise _Invalid(f'名单第 {n} 行主治医师工号不可包含换行或制表符')
                row[key] = val.strip()
            if not row['ref'] or not row['dept']:
                raise _Invalid(f'名单第 {n} 行缺少病历编号或科室')
            stage = row.pop('stage', '')
            if stage:
                try:
                    row['stage'] = record_stage(stage)
                except ValueError:
                    raise _Invalid(f'名单第 {n} 行病历阶段须为运行或归档') from None
            identity = row['ref'], row['dept'], row['event']
            if identity in seen:
                raise _Invalid(f'名单第 {n} 行重复，同次住院有多次检查请区分事件编号')
            seen.add(identity)
            result.append(row)
    if not result:
        raise _Invalid('名单为空，请从第 2 行起填写')
    return result


def _fingerprint(tasks):
    """Detect accidental edits to assignment metadata. Server-side authorization is separate."""
    payload = json.dumps(sorted(tasks), ensure_ascii=False, separators=(',', ':'))
    return hashlib.sha256(payload.encode('utf-8')).hexdigest()


def _rule(field):
    label = field['label']
    if field['key'].isdigit():
        label = f"第 {field['key']} 条  {label}"
    elif field.get('kind') == 'deadline':
        label = f"时限 {field['key'][1:]}  {label}"
    text = field.get('text')
    if text and text != field['label']:
        label += '\n' + text
    detail = '\n'.join(filter(None, [field.get('group'), field.get('tag')]))
    if field.get('kind') == 'deadline':
        detail += '\n' + field['source']
        if field['refs']:
            detail += '\n可关联条号 ' + '、'.join(field['refs'])
    return label, detail


def _height(value, width):
    # Chinese ideographs take roughly two spreadsheet column units.
    lines = sum(1 + sum(2 if ord(c) >= 128 else 1 for c in line) // width
                for line in str(value).split('\n'))
    return min(405, 16 * lines + 6)


def _validation(sheet, cells, message, **options):
    rule = DataValidation(allow_blank=True, showErrorMessage=True, showInputMessage=True,
                          error=message, prompt=message, **options)
    sheet.add_data_validation(rule)
    rule.add(cells)
    return rule


def _task_form(form, running80):
    """Old running tasks keep the same labels, keys and choices as their original sheets."""
    return form['legacy'] if form.get('running80') and not running80 else form


def _form_title(form):
    return form['title'] + (_RUNNING_SUFFIX if form.get('running80') else '')


def export(rows, catalog):
    """Create a manifest and a long editable table. One response per (assignment, field)."""
    if not 1 <= len(rows) <= MAX_TASKS:
        raise ValueError('每次导出 1 至 100 条任务明细')
    if len({r['id'] for r in rows}) != len(rows):
        raise ValueError('任务明细号重复')

    plans = []
    for task in rows:
        settings = json.loads(task['settings']) if 'settings' in task else {}
        plans.append((task, settings, _task_form(catalog[task['kind']], settings.get('running80'))))
    book = Workbook()
    book.remove(book.active)
    overview = _sheet(
        book, '任务清单', f'住院病历质控任务    {len(rows)} 份明细',
        '请核对科室、病历编号、事件编号和截止日，在“检查结果”页填写并交回整份工作簿。',
        TASK_COLUMNS, [12, 28, 12, 19, 20, 19, 16, 15, 24, 8, 12], 10)
    advice = '逐项选择判定。缺陷请填说明。请勿填写患者身份信息。'
    has_vte = any(form.get('hospital_vte') for _, _, form in plans)
    running80 = any(form.get('running80') for _, _, form in plans)
    if has_vte:
        advice += 'VTE 按经历的风险阶段核查，未经历的组留空。说明和原因填在 I 列。'
    if running80 or any(task['kind'] == 'archive' for task in rows):
        advice += '省表按处、项、次计量时填数量，第 80 条酌扣 1 至 5 分。'
    if running80:
        advice += '运行时限异常须说明。如同一问题已在省表标为缺陷，请在时限行 H 列选关联条号。'
    items = _sheet(
        book, '检查结果', '住院病历逐项检查',
        advice,
        _RUNNING_COLUMNS if running80 else ITEM_COLUMNS,
        [12, 18, 16, 54, 24 if running80 else 20, 20 if has_vte else 13, 17 if running80 else 13, 35, 14], 9)
    if running80:
        items.merge_cells('B5:I5')
        items['B5'].alignment = Alignment(wrap_text=True, vertical='center')
        items.row_dimensions[5].height = _height(advice, 160)
    _cell(overview, 3, 4, '导出日期')
    _cell(overview, 3, 5, date.today())
    _cell(overview, 3, 11, VERSION)
    _cell(items, 3, 5, '缺陷须注明事实及证据位置。待核项需核实后提交。')
    manifest, row_choices, link_rules = [], [], {}
    n = 6
    for i, (task, settings, form) in enumerate(plans, 7):
        kind = task['kind']
        basis = settings.get('basis') or form.get('basis')
        title = task['title']
        if form.get('hospital_vte') and task.get('physician_no'):
            title += '\n主治医师工号  ' + task['physician_no']
        if basis:
            title += '\n依据  ' + basis
        if task.get('feedback'):
            title += '\n退回意见  ' + task['feedback']
        project = task['stage'] + ' · ' + _form_title(form)
        info = [task['id'], title, task['month'], task['ref'], task['dept'],
                task['event'], task['inspector'] or '', task['due'], project, task['revision'], kind]
        manifest.append(info)
        for j, value in enumerate(info, 2):
            if j == 9 and value:
                value = date.fromisoformat(value)
            _cell(overview, i, j, value, center=j in (2, 4, 9))
        overview.row_dimensions[i].height = max(
            _height(v, w) for v, w in zip(info, (10, 25, 10, 16, 16, 16, 14, 14, 20)))
        for field in form['fields']:
            n += 1
            key = field['key']
            answer = task['answers'].get(key, {})
            label, detail = _rule(field)
            note = answer.get('note', '')
            choices = field.get('choices', STATUS)
            is_deadline = field.get('kind') == 'deadline'
            row_choices.append((choices, is_deadline))
            number = answer.get('count')
            if is_deadline:
                number = int(answer['link']) if answer.get('link') else None
                refs = tuple(field['refs'])
                if refs:
                    if refs in link_rules:
                        link_rules[refs].add(f'H{n}')
                    else:
                        link_rules[refs] = _validation(
                            items, f'H{n}', '时限异常可关联同一份病历中的省表缺陷条号',
                            type='list', formula1='"' + ','.join(refs) + '"')
            values = (task['id'], task['ref'], task['event'], label, detail,
                      choices.get(answer.get('status'), ''), number, note, key)
            for j, value in enumerate(values, 2):
                editable = j in (7, 9) or (j == 8 and (field.get('kind') in ('count', 'judge')
                                                       or bool(field.get('refs'))))
                c = _cell(items, n, j, value, editable=editable, center=j in (2, 6, 7, 8))
                if j == 8:
                    c.number_format = '0'
            items.row_dimensions[n].height = max(
                _height(v, w) for v, w in zip(values, (10, 15, 14, 48, 18, 10, 11, 30)))
    _cell(overview, 3, 12, _fingerprint(manifest))
    first, rules, amounts = 7, {}, None
    for (choices, is_deadline), group in groupby(row_choices):
        last = first + sum(1 for _ in group) - 1
        cells = f'G{first}:G{last}'
        options = tuple(choices.values())
        if options in rules:
            rules[options].add(cells)
        else:
            rules[options] = _validation(items, cells, '请从列表选择检查结论', type='list',
                                         formula1='"' + ','.join(options) + '"')
        if not is_deadline:
            cells = f'H{first}:H{last}'
            if amounts is None:
                amounts = _validation(items, cells, '填写正整数。第 80 条填 1 至 5 分。', type='whole',
                                      operator='between', formula1='1', formula2='999')
            else:
                amounts.add(cells)
        first = last + 1
    _validation(items, f'I7:I{n}', '缺陷说明最多 500 字', type='textLength',
                operator='lessThanOrEqual', formula1='500')
    for sheet, last in ((overview, 'J'), (items, 'I')):
        sheet.print_area = f'B1:{last}{sheet.max_row}'
        sheet.auto_filter.ref = f'B6:{last}{sheet.max_row}'
        sheet.protection.sheet = True
        sheet.protection.autoFilter = False
    return _save(book)


def _body(sheet, columns, last):
    rows = _rows(sheet, len(columns) + 1, last)
    for i, values in rows:
        if i == 3 and columns == TASK_COLUMNS:
            if values[10] != VERSION:
                raise _Invalid('请使用当前版本的质控任务表')
            yield i, values[11]
        if i == 6 and values != ['', *columns]:
            raise _Invalid('表头不匹配，请从质控工作台重新导出')
        if i > 6 and any(v != '' for v in values):
            if values[0] != '':
                raise _Invalid(f'第 {i} 行超出模板列范围')
            yield i, values[1:]


def _answers(values, field, n, choices=STATUS):
    status, count, note = values
    if status == '' and count == '' and note == '':
        return None
    codes = CHOICES if choices is STATUS else {label: key for key, label in choices.items()}
    if status not in codes:
        raise _Invalid(f'检查结果第 {n} 行须选择有效的判定')
    if not isinstance(note, str) or len(note) > 500:
        raise _Invalid(f'检查结果第 {n} 行说明应为 500 字以内的文本')
    answer = dict(status=codes[status], note=note.strip())
    if count != '':
        if isinstance(count, str) and re.fullmatch('[1-9][0-9]{0,2}', count):
            count = int(count)
        if field.get('kind') == 'deadline':
            if (answer['status'] not in ('late', 'missing', 'fail') or type(count) is not int
                    or str(count) not in field['refs']):
                raise _Invalid(f'检查结果第 {n} 行须按时限异常选择可关联的省表条号，其他情况留空')
            answer['link'] = str(count)
            return answer
        limit = {'count': 999, 'judge': 5}.get(field.get('kind'), 0)
        if answer['status'] != 'fail' or type(count) is not int or not 1 <= count <= limit:
            raise _Invalid(f'检查结果第 {n} 行的数量或酌扣分不适用或超限')
        answer['count'] = count
    return answer


def parse(data, catalog, *, include_assignment=False):
    """Validate template and references first. Caller separately verifies database state."""
    running = catalog.get('running', {})
    last_row = 6 + MAX_TASKS * len(running['fields']) if running.get('running80') else _OLD_LAST_ROW
    with _open(data, last_row) as book:
        if book.sheetnames != ['任务清单', '检查结果']:
            raise _Invalid('需同时保留原始任务清单和检查结果页')
        tasks, manifest, expected = {}, [], {}
        fingerprint = None
        headings = ITEM_COLUMNS
        for n, info in _body(book.worksheets[0], TASK_COLUMNS, MAX_TASKS + 6):
            if n == 3:
                fingerprint = info
                continue
            task_id, heading, month, ref, dept, event, inspector, due, project, revision, kind = info
            stage, _, title = str(project).partition(' · ')
            current = bool(kind == 'running' and running.get('running80')
                           and title == _form_title(running))
            if current:
                headings = _RUNNING_COLUMNS
            if (type(task_id) is not int or task_id < 1 or task_id in tasks
                    or type(revision) is not int or revision < 0
                    or kind not in catalog or (not current and title != catalog[kind]['title'])
                    or stage not in ('运行', '归档') or stage != record_stage(stage, kind)):
                raise _Invalid(f'任务清单第 {n} 行明细号重复或任务版本不符')
            manifest.append(info)
            tasks[task_id] = dict(id=task_id, revision=revision, ref=ref, dept=dept,
                                  event=event, kind=kind, stage=stage, answers={})
            if include_assignment:
                tasks[task_id]['assignment'] = dict(title=heading, month=month,
                                                    worker=inspector, due=due)
                tasks[task_id]['running80'] = current
            for field in _task_form(catalog[kind], current)['fields']:
                expected[task_id, field['key']] = field
        if not tasks or _fingerprint(manifest) != fingerprint:
            raise _Invalid('任务清单已变更或不完整，请核对原始工作簿')
        for n, values in _body(book.worksheets[1], headings, max(_OLD_LAST_ROW, 6 + len(expected))):
            task_id, ref, event, label, detail, status, count, note, key = values
            field = expected.pop((task_id, key), None)
            task = tasks.get(task_id)
            if (type(task_id) is not int or not field or not task
                    or (ref, event) != (task['ref'], task['event'])
                    or (label, detail) != _rule(field)):
                raise _Invalid(f'检查结果第 {n} 行重复、编号错位或条款已变更')
            answer = _answers((status, count, note), field, n, field.get('choices', STATUS))
            if answer is not None:
                task['answers'][key] = answer
        if expected:
            raise _Invalid('检查条目缺失，请保留全部条目')
        return list(tasks.values())


_MODES = {'monthly': '月度检查', 'special': '临时专项', 'direct': '医务科抽检'}
_REVIEWED = {'closed': '已审阅', 'rectify': '待回报', 'replied': '待核验', 'verified': '已销号'}
_GROUP = ('检查月', '任务安排', '检查项目', '任务号')
_VTE_COLUMNS = ('序号', '科室', '病历代号', _PHYSICIAN, '接受初始VTE风险评估', 'VTE多时点动态评估',
                '低危基础预防措施实施', '中高危接受出血风险评估', '中高危规范预防措施实施',
                '中高危VTE检查送检', '说明', '是否为缺陷病历', '风险阶段', '审阅状态', '任务号')


def _vte_detail(number, form, row, answers):
    """One line per admission. Report only the human conclusion and required exceptions."""
    labels = {f['key']: f['choices'].get(answers.get(f['key'], {}).get('status'), '')
              for f in form['fields']}
    notes = [answers.get('conclusion', {}).get('note', '')]
    for key, code, prefix in (('risk', 'unknown', '风险未明确'), ('testing', 'na', '送检不适用')):
        answer = answers.get(key, {})
        if answer.get('status') == code and answer.get('note'):
            notes.append(prefix + '原因  ' + answer['note'])
    return (number, row['dept'], row['ref'], row.get('physician_no', ''), labels['initial'],
            labels['dynamic'], labels['basic'], labels['bleeding'], labels['prevention'],
            labels['testing'], '\n'.join(filter(None, notes)), labels['conclusion'], labels['risk'],
            '已送审' if row['state'] == 'submitted' else '已审阅', row['task'])


def _report_page(book, name, title, hint, headings, widths, rows, empty):
    last = len(headings) + 1
    sheet = _sheet(book, name, title, hint, headings, widths, last)
    _cell(sheet, 3, 4, '导出日期')
    _cell(sheet, 3, 5, date.today())
    if not rows:
        _cell(sheet, 7, 2, empty).alignment = Alignment(vertical='center')
    for n, values in enumerate(rows, 7):
        height = 22
        for col, (value, width) in enumerate(zip(values, widths), 2):
            _cell(sheet, n, col, value, center=not isinstance(value, str) or len(value) < 10)
            height = max(height, _height(value, width - 2))
        sheet.row_dimensions[n].height = height
    end = get_column_letter(last)
    if rows:
        sheet.auto_filter.ref = f'B6:{end}{sheet.max_row}'
    sheet.print_area = f'B1:{end}{sheet.max_row}'


def _issue_labels(form, findings):
    """Keep linked timing findings with the original issue, without exporting free text."""
    labels = {}
    for field in form['fields']:
        key = field['key']
        answer = findings.get(key, {})
        status = answer.get('status')
        if field.get('kind') == 'deadline' and status in ('late', 'missing', 'fail'):
            timing = f"时限 {key[1:]} {field['label']} · {field['choices'][status]}"
            link = answer.get('link')
            if link in labels:
                labels[link].append(f"{timing}（关联第 {link} 条）")
            else:
                labels[key] = [timing]
        elif status == 'fail':
            prefix = f'第 {key} 条 ' if key.isdigit() else ''
            labels[key] = [prefix + field['label']]
    return labels


def summary(rows, catalog, month=None, empty_tasks=()):
    """Frozen reporting snapshot. Only the hospital VTE sheet carries the form's explanation."""
    groups = defaultdict(list)
    zero_running = set()
    for task in empty_tasks:
        if task['population']==0 and (month is None or task['month']==month):
            groups[task['month'],task['mode'],task['kind'],task['id']] = []
            if (task['kind'] == 'running' and 'settings' in task.keys()
                    and json.loads(task['settings']).get('running80')):
                zero_running.add(task['id'])
    for row in rows:
        if month is None or row['month'] == month:
            groups[row['month'], row['mode'], row['kind'], row['task']].append(row)
    progress, grades, issues, vte = [], [], [], []
    mode_order = {mode: index for index, mode in enumerate(_MODES)}
    for period, mode, kind, task in sorted(groups, key=lambda k: (k[0], mode_order[k[1]], k[3])):
        items = groups[period, mode, kind, task]
        form = _task_form(catalog[kind], items[0].get('running80') if items else task in zero_running)
        title = _form_title(form)
        key = (period, _MODES[mode], title if items else title+' · 零申报', task)
        selected = [r for r in items if r['state'] != 'excluded']
        counts = Counter(r['state'] for r in selected)
        reviewed = [r for r in selected if r['state'] in _REVIEWED]
        pending = len(selected) - counts['submitted'] - len(reviewed)
        grade = Counter(r['grade'] for r in reviewed)
        all_refs = len({r['ref'] for r in items})
        selected_refs = len({r['ref'] for r in selected})
        reviewed_issues = 0
        for row in selected:
            state = row['state']
            if state not in _REVIEWED and state != 'submitted':
                continue
            findings = row['result'].get('answers', {})
            if form.get('hospital_vte'):
                vte.append(_vte_detail(len(vte) + 1, form, row, findings))
            grouped = _issue_labels(form, findings)
            if state in _REVIEWED:
                reviewed_issues += len(grouped)
            labels = [label for group in grouped.values() for label in group]
            # Group by assignment, preserving all labels even in very long 80-clause reviews.
            for i in range(0, len(labels), 8):
                issues.append((*key, row['id'], row['ref'], row['dept'], row['event'],
                               _REVIEWED.get(state, '待审阅'), '\n'.join(labels[i:i+8])))
        stages = Counter(r['stage'] for r in selected)
        progress.append((*key, all_refs, selected_refs, len(selected), pending,
                         counts['submitted'], len(reviewed), reviewed_issues, stages['运行'], stages['归档']))
        grades.append((*key, len(reviewed), *(grade[g] if kind == 'archive' else None for g in '甲乙丙'),
                       counts['rectify'], counts['replied'], counts['verified']))

    book = Workbook()
    book.remove(book.active)
    caption = f'{month}  ' if month else ''
    _report_page(
        book, '任务进度', caption + '病历质控月报',
        '病历份数在各任务内按编号去重。待提交含退回补充，待审阅仅含已提交明细。问题数按已审阅的缺陷条目统计。',
        _GROUP + ('名单份数', '应查份数', '应查明细', '待提交', '待审阅', '已审阅', '问题数', '运行明细', '归档明细'),
        (14, 16, 23, 14, 14, 14, 14, 13, 13, 13, 13, 14, 14), progress, '本期没有检查明细。')
    _report_page(
        book, '分级与整改', caption + '病历等级及整改进度',
        '按已审阅明细统计，仅归档常规列示等级。待回报、待核验、已销号仅统计已下发整改的明细。',
        _GROUP + ('已审阅', '甲级', '乙级', '丙级', '待回报', '待核验', '已销号'),
        (14, 16, 23, 14, 13, 12, 12, 12, 13, 13, 13), grades, '本期没有检查明细。')
    _report_page(
        book, '问题清单', caption + '质控问题明细',
        '待审阅条目供复核，尚未计入已审阅问题数。同一明细含多条缺陷时分行列示。请按明细号查阅原始记录。',
        _GROUP + ('明细号', '病历编号', '科室', '事件编号', '当前进度', '缺陷条目'),
        (14, 16, 20, 14, 12, 17, 19, 15, 14, 43), issues, '本期没有已提交的缺陷条目。')
    if any(catalog[kind].get('hospital_vte') for _, _, kind, _ in groups):
        _report_page(
            book, 'VTE 明细', caption + 'VTE 病历质控明细',
            '同一任务内每份病历一行，未经历的风险阶段留空。缺陷病历由质控员判定，已送审明细待医务科审阅。',
            _VTE_COLUMNS, (9, 18, 18, 16, 16, 16, 17, 18, 18, 16, 42, 15, 17, 14, 12),
            vte, '本期没有已送审或已审阅的 VTE 病历。')
        book['VTE 明细'].row_dimensions[6].height = 44
    return _save(book)

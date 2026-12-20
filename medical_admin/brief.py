"""Optional, explicitly confirmed summaries for office work only. Local summaries never call this."""
from dataclasses import dataclass, field
from http.client import HTTPConnection, HTTPSConnection, HTTPException
import json
import re
import secrets
import time
from urllib.parse import urlsplit

from .backup import write_private
from .db import Conflict, ValidationError
from .office import Office, STATUSES


# Construct outbound descriptions from a closed vocabulary. No substring outside
# this vocabulary, even an unknown name embedded in free text, becomes a prompt.
TERMS = (
    '工作总结','工作计划','工作安排','工作部署','工作进展','工作台账','管理制度','年度计划','会议纪要',
    '季度汇总','月度汇总','年度汇总','周报','月报','统计报表','数据统计','资料归档','资料整理','资料核对',
    '材料催收','材料收集','材料汇总','文件起草','文件修订','文件审核','通知发布','质量检查','质量管理',
    '检查反馈','持续改进','整改反馈','问题整改','跟踪评价','进度跟踪','流程优化','制度修订','清单核对',
    '应急演练','日程安排','业务协调','专项检查','例行检查','例会','会议','总结','汇报','通知','计划',
    '督办','调研','检查','协调','审核','审批','复核','核对','推进','落实','沟通','整理','整理完成',
    '统计','汇总','催收','发放','归档','补正','补充','修订','报送','提交','收集','跟进','确认','反馈',
    '按期完成','已完成','已落实','已核对','已提交','已报送','已归档','已反馈','已通知','已收齐',
    '待提交','待确认','待反馈','待补充','待处理','待审核','进行中','已安排','延期','暂停','未完成',
    '未提交','未报送','未核对','未反馈','未落实','未归档','未收齐','未通过','未确认','未通知',
)
PHRASES = re.compile('|'.join(map(re.escape,sorted(TERMS,key=len,reverse=True))))
EXCLUDE = re.compile(r'培训|会诊|补考|考试|成绩|考核|病历|病案|患者|病人|诊断|住院号|身份证|MDT',re.I)
TEMPLATES = {'week':'科务会周会通报','month':'医务科月度工作总结'}
FIXED_CHECK = '连接测试，请仅回复 OK。'
UNAVAILABLE = '接口暂时不可用，请核对配置或使用本地大纲。'
MAX_OUTPUT = 40000


def phrases(text):
    # Strip paths, file names and addresses before looking for work terms.
    safe = re.sub(r'\S*(?:[/\\@]|\.[A-Za-z0-9]{1,9})\S*',' ',text)
    kept = []
    for clause in re.split(r'[，,。；;！!\n]',safe):
        # Unknown negation must not be shortened to a positive result.
        clause = clause.replace('尚未','未').replace('还未','未')
        if re.search(r'未|没|不|无|否|取消|撤回|作废|并非|暂缓|待定|[？?]',PHRASES.sub('',clause)):
            continue
        kept.extend(PHRASES.findall(clause))
    return '、'.join(list(dict.fromkeys(kept))[:10])


def materials(store, body):
    if (not isinstance(body,dict) or set(body)!={'start','end','revision','template','items'}
            or type(body['revision']) is not int or not isinstance(body['template'],str)
            or body['template'] not in TEMPLATES or not isinstance(body['items'],list)
            or not 1<=len(body['items'])<=200):
        raise ValidationError('请选择 1 至 200 项办公事项并核对期间')
    snapshot = Office(store).work_item_summary(body['start'],body['end'])
    if snapshot['revision']!=body['revision']:
        raise Conflict('选材后资料已变化，请刷新简报')
    source = {r['id']:r for r in snapshot['items']}
    result,seen = [],set()
    omitted = 0
    for picked in body['items']:
        if (not isinstance(picked,dict) or set(picked)!={'id','notes'}
                or not isinstance(picked['id'],str) or picked['id'] in seen or picked['id'] not in source
                or not isinstance(picked['notes'],list) or len(picked['notes'])>50):
            raise ValidationError('选材编号重复、超出期间或备注过多')
        seen.add(picked['id'])
        row = source[picked['id']]
        indexes = picked['notes']
        if (any(type(i) is not int or i not in row['period_note_indexes'] for i in indexes)
                or len(indexes)!=len(set(indexes))):
            raise ValidationError('请只选用本期的推进备注')
        if (row['kind']=='memos' or row.get('related') or row['status'] not in STATUSES
                or EXCLUDE.search(' '.join([row['title'],row.get('content',''),*row.get('tags',[])]))):
            omitted += 1
            continue
        notes = []
        for i in indexes:
            note = row['notes'][i]['text']
            if EXCLUDE.search(note):
                continue
            excerpt = phrases(note)
            if excerpt:
                notes.append(excerpt)
        result.append({'标题':phrases(row['title']) or '办公事项','状态':row['status'],'备注':notes})
    if not result:
        raise ValidationError('所选资料均不适合发送，请使用本地大纲。')
    if len(json.dumps(result,ensure_ascii=False))>24000:
        raise ValidationError('选材过多，请减少勾选的事项或备注。')
    return result,omitted


@dataclass(frozen=True)
class Settings:
    base: str
    model: str
    key: str = field(repr=False)

    def __post_init__(self):
        if (not all(isinstance(v,str) for v in (self.base,self.model,self.key)) or
                not re.fullmatch(r'[A-Za-z0-9._:/-]{1,160}',self.model)
                or not re.fullmatch(r'[\x21-\x7e]{0,2048}',self.key)
                or not re.fullmatch(r'[A-Za-z0-9.:\[\]/_-]{1,600}',self.base)):
            raise ValidationError('请核对接口地址、模型名称和密钥格式')
        try:
            parsed = urlsplit(self.base)
            port = parsed.port
        except ValueError as error:
            raise ValidationError('接口地址或端口无效') from error
        if (not parsed.hostname or parsed.username or parsed.password or parsed.fragment or parsed.query
                or port==0 or '..' in parsed.path.split('/') or parsed.path.endswith('/chat/completions')):
            raise ValidationError('请填写 API Base URL，不含凭据、查询参数或对话路径')
        local = parsed.hostname in ('localhost','127.0.0.1','::1')
        if parsed.scheme!='https' and not (local and parsed.scheme=='http'):
            raise ValidationError('远程接口须使用 HTTPS，仅回环地址可使用 HTTP')
        if not local and not self.key:
            raise ValidationError('远程接口需要单独填写 API Key')

    def public(self):
        return dict(base=self.base,model=self.model,has_key=bool(self.key),configured=True)


def response_text(response, stream):
    if response.status!=200:
        raise ValidationError(UNAVAILABLE)
    if not stream or response.headers.get_content_type()!='text/event-stream':
        raw=response.read(512*1024+1)
        if len(raw)>512*1024:
            raise ValidationError(UNAVAILABLE)
        value=json.loads(raw)['choices'][0]['message']['content']
        if not isinstance(value,str):
            raise ValidationError(UNAVAILABLE)
        yield value
        return
    size = 0
    stop = time.monotonic()+90
    final = False
    while True:
        line = response.readline(65537)
        if not line:
            if final:
                return
            raise ValidationError('生成中途断开，本地简报仍保留。')
        size += len(line)
        if len(line)>65536 or size>2*1024*1024 or time.monotonic()>stop:
            raise ValidationError(UNAVAILABLE)
        if not line.startswith(b'data:'):
            continue
        value = line[5:].strip()
        if value==b'[DONE]':
            return
        chunk = json.loads(value)
        if 'error' in chunk:
            raise ValidationError(UNAVAILABLE)
        if not chunk.get('choices'):
            continue
        first = chunk['choices'][0]
        if first.get('finish_reason') is not None:
            if first.get('finish_reason')!='stop':
                raise ValidationError('接口未完整生成，请减少选材或改用本地大纲。')
            final = True
        delta = first.get('delta',{}).get('content')
        if delta is not None:
            if not isinstance(delta,str):
                raise ValidationError(UNAVAILABLE)
            yield delta


def complete(settings, messages, *, stream=True):
    """Use the configured endpoint directly. No system proxy, redirects, logging or retries."""
    parsed = urlsplit(settings.base)
    connection = HTTPSConnection if parsed.scheme=='https' else HTTPConnection
    client = connection(parsed.hostname,parsed.port,timeout=15)
    request = dict(model=settings.model,messages=messages,stream=stream)
    headers={'Content-Type':'application/json','Accept':'text/event-stream' if stream else 'application/json'}
    if settings.key:
        headers['Authorization']='Bearer '+settings.key
    try:
        client.request('POST',parsed.path.rstrip('/')+'/chat/completions',
                       json.dumps(request,ensure_ascii=False).encode('utf-8'),headers)
        with client.getresponse() as response:
            total, pending, has_text = 0,'',False
            for delta in response_text(response,stream):
                total += len(delta)
                if total>MAX_OUTPUT:
                    raise ValidationError('生成内容过长，请减少选材。')
                has_text = has_text or bool(delta.strip())
                pending += delta
                if settings.key:
                    # Retain only a possible secret prefix split across consecutive chunks.
                    pending = pending.replace(settings.key,'[已移除]')
                    tail = min(len(pending),len(settings.key)-1)
                    while tail and not pending.endswith(settings.key[:tail]):
                        tail -= 1
                    if tail:
                        if pending[:-tail]:
                            yield pending[:-tail]
                        pending = pending[-tail:]
                        continue
                if pending:
                    yield pending
                    pending = ''
            if not has_text:
                raise ValidationError(UNAVAILABLE)
            if pending:
                yield pending
    except ValidationError:
        raise
    except (HTTPException,OSError,ValueError,KeyError,IndexError,TypeError,AttributeError,UnicodeError,RecursionError):
        raise ValidationError(UNAVAILABLE) from None
    finally:
        client.close()


class BriefService:
    """Each preview is session-bound, single use, expires quickly and contains no source records."""
    def __init__(self,store):
        self.store = store
        self.path = store.path.parent/'brief.local.json'
        self.reviews = {}

    def settings(self):
        if self.path.is_symlink():
            raise ValidationError('请核对本机接口配置文件')
        if not self.path.exists():
            return None
        try:
            data=json.loads(self.path.read_text(encoding='utf-8'))
            return Settings(**data)
        except (ValueError,OSError,TypeError):
            raise ValidationError('本机接口配置不可用，请重新配置。') from None

    def public(self):
        config = self.settings()
        return config.public() if config else dict(base='',model='',has_key=False,configured=False)

    def save(self,body):
        if body=={'disable':True}:
            if self.path.is_symlink():
                raise ValidationError('请核对本机接口配置文件')
            self.path.unlink(missing_ok=True)
            self.reviews.clear()
            return self.public()
        if (not isinstance(body,dict) or set(body)!={'base','model','key'} or
                not all(isinstance(v,str) for v in body.values())):
            raise ValidationError('请填写接口设置')
        base=body['base'].strip().rstrip('/')
        key=body['key'].strip()
        if not key:
            old=self.settings()
            if old and old.base==base:
                key=old.key
        config=Settings(base,body['model'].strip(),key)
        if self.path.is_symlink():
            raise ValidationError('请核对本机接口配置文件')
        write_private(self.path,dict(base=base,model=config.model,key=key))
        self.reviews.clear()
        return config.public()

    def configured(self):
        result = self.settings()
        if not result:
            raise ValidationError('未设置接口。可直接生成本地大纲，或到数据管理的系统设置中配置。')
        return result

    def preview(self,session,body):
        config = self.configured()
        selected,omitted = materials(self.store,body)
        template=TEMPLATES[body['template']]
        messages=[
            dict(role='system',content='请根据以下脱敏办公事项，用中文撰写'+template+
                 '。只写有依据的进展、待办与风险。不得虚构身份、数量、日期和结论，不做医疗判断。'),
            dict(role='user',content=json.dumps(selected,ensure_ascii=False,separators=(',',':')))]
        now = time.monotonic()
        self.reviews={k:v for k,v in self.reviews.items() if v[0]>now}
        ticket = secrets.token_urlsafe(32)
        self.reviews[session]=(now+300,ticket,config,body['revision'],messages)
        return dict(base=config.base,model=config.model,ticket=ticket,items=selected,omitted=omitted,
                    instruction=messages[0]['content'])

    def authorize(self,session,body):
        if (not isinstance(body,dict) or set(body)!={'ticket','confirmed'}
                or body['confirmed'] is not True or not isinstance(body['ticket'],str)):
            raise ValidationError('请先核对本次选材并明确确认发送。')
        review = self.reviews.pop(session,None)
        with self.store.connect() as conn:
            revision=self.store.revision(conn)
        if (not review or review[0]<time.monotonic() or review[3]!=revision
                or not secrets.compare_digest(review[1].encode(),body['ticket'].encode())
                or self.configured()!=review[2]):
            raise Conflict('资料、接口或登录状态已变化，请重新核对发送内容。')
        return review[2],review[4]

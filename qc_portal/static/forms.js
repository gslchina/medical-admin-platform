(() => {
  'use strict';
  const statuses = {pending:'待核', pass:'符合', fail:'缺陷', na:'不适用'};

  function node(tag, cls, text) {
    const el = document.createElement(tag);
    if (cls) el.className = cls;
    if (text !== undefined) el.textContent = text;
    return el;
  }

  function button(label, action) {
    const el = node('button', '', label);
    el.type = 'button';
    el.addEventListener('click', action);
    return el;
  }

  function accessible(el, title) {
    el.setAttribute('aria-label', title);
    return el;
  }

  // Character bigrams and trigrams avoid a network tokenizer or a word list.
  // Weights are learned solely from this checklist, never from reviewed cases.
  function terms(text) {
    const words = text.normalize('NFKC').toLowerCase()
      .replace(/条码/g, '条形码').replace(/疗效/g, '效果').replace(/签字/g, '签名')
      .replace(/没(?:有)?(?:找到|看到)|未见|漏写|缺少|没有|^无/g, '缺')
      .replace(/没贴|未粘贴/g, '未贴').replace(/首程/g, '首次病程')
      .replace(/(手术|出院)或(麻醉|死亡)记录/g, '$1记录 $2记录')
      .match(/[\p{L}\p{N}]+/gu) || [];
    const counts = new Map();
    for (const word of words) {
      for (const size of [2, 3]) {
        for (let i = 0; i <= word.length - size; i++) {
          const gram = word.slice(i, i + size);
          counts.set(gram, (counts.get(gram) || 0) + 1);
        }
      }
    }
    return counts;
  }

  function suggestRules(phrase, fields) {
    const query = phrase.normalize('NFKC').replace(/\s+/g, '');
    const weak = '请补充具体的文书、环节和疑点，或直接逐项核查。';
    if (/是否|不确定|尚不明确|暂不清楚|待核|无法判断|可能|似乎|[?？]/.test(query)) {
      return {matches:[], message:'描述尚未确认，请先核实证据。'};
    }
    const noIssue = /未(?:见|发现)(?:明显)?(?:异常|缺陷|问题|不合规|不完整|缺失)|(?:无|没有|没)(?:任何|明显)?(?:异常|缺陷|问题|遗漏|缺项|缺失)|并非缺|不缺|(?:无|未发生)(?:不良|输血)反应/;
    const resolved = /已(?:经)?(?:补|完成|记录|签名|签字|评价)|(?:记录|签名|签字|资料|项目|条形码)(?:均|已)?(?:齐全|完整|合格|无误)|均(?:合格|符合|完整)/;
    if (noIssue.test(query) || resolved.test(query)) {
      return {matches:[], message:'描述含正常、已完成或已补正的表述。若另有缺陷，请单独描述。'};
    }
    // A keyword alone doesn't establish an omission.
    const concern = /缺|未|漏|无|没|不|错|超时|延迟|晚|早于|后才|丢失|空白|矛盾|简单|涂改|代签|篡改|伪造|有误|破损|颠倒|冗长|混淆/;
    const subject = query.replace(/病历|记录|书写|不完整|缺少|填写|没有|不足|无|不全|签字|签名|缺失|缺项|缺陷|不规范|文书|问题|未见|遗漏|错误|[，。！、]/g, '');
    if (!concern.test(query) || subject.length < 2) return {matches:[], message:weak};
    const queryTerms = terms(query);
    if (queryTerms.size < 3) return {matches:[], message:weak};

    // Sublinear TF × smoothed IDF, with cosine length normalization. Match
    // short reasons separately so long printed clauses do not drown them out.
    const documents = fields.filter(f => f.kind !== 'judge').map(field => ({
      field, counts:terms([field.label, field.text, ...(field.reasons || [])].join(' '))
    }));
    const frequency = new Map();
    for (const {counts} of documents) {
      for (const word of counts.keys()) frequency.set(word, (frequency.get(word) || 0) + 1);
    }
    const idf = word => 1 + Math.log((documents.length + 1) / (1 + (frequency.get(word) || 0)));
    function vector(counts) {
      const weights = new Map();
      let norm = 0;
      for (const [word, count] of counts) {
        const weight = (1 + Math.log(count)) * idf(word);
        weights.set(word, weight);
        norm += weight * weight;
      }
      return {weights, norm:Math.sqrt(norm)};
    }
    const input = vector(queryTerms);
    function compare(counts) {
      const {weights, norm} = vector(counts);
      const matched = [];
      let dot = 0;
      for (const [word, weight] of weights) {
        if (!input.weights.has(word)) continue;
        dot += weight * input.weights.get(word);
        matched.push(word);
      }
      return {score:norm ? dot / (norm * input.norm) : 0, matched};
    }
    const generic = /^(病历|记录|不全|不完整|完整|缺项|填写|不规范|不合格|缺失|缺少|问题|医师|缺签|签名|未签|缺记|缺记录|缺签名|缺漏|没有|未写|错误|遗漏|无记|无记录|记录不|录不完|录不|不完)$/;
    const omission = /缺|没有|未见|^无/.test(query);
    const timing = /时间|超时|未在|不及时|延迟|晚|小时/.test(query);
    const ranked = [];
    for (const {field, counts} of documents) {
      const {matched, score} = compare(counts);
      const specific = matched.filter(word => !generic.test(word));
      if (!specific.length || score < 0.055) continue;
      if (queryTerms.has('首次病') && !counts.has('首次病')) continue;
      if (counts.has('临终') && !queryTerms.has('临终')) continue;
      const reasons = field.reasons?.length ? field.reasons : [field.text];
      const best = reasons.map(reason => ({reason, ...compare(terms(reason))}))
        .filter(r => r.matched.some(word => specific.includes(word) || word === '不完整'))
        .filter(r => !/超时|不及时/.test(r.reason) || timing)
        .filter(r => !/已排除/.test(r.reason) || query.includes('已排除'))
        .filter(r => !/不规范/.test(r.reason) || !omission || /不规范|不完整/.test(query))
        .filter(r => !/术后/.test(r.reason) || !query.includes('术前'))
        .filter(r => !/术前/.test(r.reason) || !query.includes('术后'))
        .map(r => ({...r, score:r.score * (/签名|签字/.test(query) && /签名|签字/.test(r.reason) ? 2 : 1)}))
        .sort((a,b) => b.score - a.score)[0];
      if (!best && specific.length < 3) continue;
      const words = specific.sort((a,b) => b.length - a.length || idf(b) - idf(a))
        .filter((word, i, all) => !all.slice(0, i).some(prev => prev.includes(word)));
      ranked.push({field, reason:best?.reason || '请逐项复核' + field.label, matched:words.slice(0, 3),
        rank:score + 0.5 * (best?.score || 0)});
    }
    ranked.sort((a,b) => b.rank - a.rank);
    const matches = ranked.filter(r => r.rank >= Math.max(0.15, ranked[0].rank * 0.55)).slice(0, 3);
    return {matches, message:matches.length ? '' : weak};
  }

  // Only suggest a printed reason. A duration, ordinal or bag count is not
  // a number of defects. The user checks applicability and confirms each one.
  function runningAdvice(phrase, fields) {
    const text = phrase.normalize('NFKC').replace(/\s+/g, '');
    const unclear = /调不出|无法核实|暂(?:时)?无法|不确定|是否|可能|待核|[?？]|未到期|尚未到|不适用|并非|否认/;
    const negative = /未(?:见|发现)(?:明显)?(?:异常|问题|缺陷)|(?:没有|并未|未|无|不)(?:发现|见|发生)?(?:超时|迟写|延迟)|按时完成|规定时间内完成/;
    if (unclear.test(text) || negative.test(text)) {
      return {matches:[], message:'请先核实适用时点和原件，当前描述不能确认缺陷。'};
    }
    const rules = fields.filter(f => /^\d+$/.test(f.key));
    let exact;
    const elapsed = text.match(/入院(?:后)?(?:首次病程(?:记录|录)?|首程|入院记录|首次查房记录)?(\d+(?:\.\d+)?)小时(?:后)?才(?:完成|记录|书写)/);
    const deadline = /首次.{0,7}查房/.test(text) ? 48 : /首次病程|首程/.test(text) ? 8 : /入院记录/.test(text) ? 24 : 0;
    if (elapsed && (!deadline || Number(elapsed[1]) <= deadline)) {
      return {matches:[], message:'这段时长不能确认已超时，请核对起算点及原件。'};
    }
    if (/超时|迟写|延迟|逾期/.test(text) || elapsed) {
      if (/首次.{0,7}查房/.test(text)) exact = ['31', 0];
      else if (/首次病程|首程/.test(text)) exact = ['7', 1];
      else if (/入院记录|住院病历/.test(text)) exact = ['7', 0];
      else if (/手术记录/.test(text)) exact = ['7', 2];
    } else if (/医患沟通/.test(text) && /简单|不规范/.test(text)) {
      exact = ['70', 1];
    }
    const field = exact && rules.find(f => f.key === exact[0]);
    const result = field ? {matches:[{field, reason:field.reasons[exact[1]]}]} : suggestRules(text, rules);
    for (const entry of result.matches) {
      entry.count = 1;
      if (entry.field.kind !== 'count') continue;
      const unit = entry.field.unit;
      const match = text.match(/(?:^|[，。、共计有漏缺了])([一二两三四五六七八九十]|[1-9]\d{0,2})(次|处|项)/);
      if (match && match[2] === unit) {
        entry.count = Number(match[1]) || '〇一二三四五六七八九十'.indexOf(match[1].replace('两','二'));
      }
    }
    return result;
  }

  function lookup(fields, jump, rows) {
    const box = node('details', 'qcf-assist');
    const summary = node('summary', '', '按问题描述查找条款');
    const text = node('p', 'qcf-help', '本机按当前表的条文与理由推荐候选项。请勿填写个人身份信息。引用理由只填写说明，结论和扣分仍需质控员核实。');
    const search = node('div', 'qcf-tools');
    const input = accessible(node('input'), '简述待核实的问题');
    input.type = 'search';
    input.maxLength = 200;
    input.placeholder = '例如 输血后缺疗效评价';
    const result = node('div', 'qcf-results');
    result.setAttribute('aria-live', 'polite');
    function suggest() {
      const {matches, message} = suggestRules(input.value, fields);
      result.replaceChildren();
      if (message) result.append(node('p', 'qcf-help', message));
      matches.forEach(({field, matched, reason}) => {
        const item = node('div', 'qcf-match');
        const title = (/^\d+$/.test(field.key) ? field.key + ' · ' : '') + field.label;
        const action = button(title, () => jump(field.key));
        const head = node('div', 'qcf-tools');
        head.append(action);
        if (field.tag) head.append(node('span', field.kind === 'heavy' ? 'qcf-severe' : 'qcf-rate', field.tag));
        const evidence = node('p', 'qcf-help', '本表匹配词 · ' + matched.join('、'));
        const copy = button('引用理由到说明', () => {
          const row = rows.get(field.key);
          const note = row.note;
          if (!note.value.split('\n').includes(reason)) {
            const next = [note.value, reason].filter(Boolean).join('\n');
            if (next.length > note.maxLength) {
              evidence.textContent = '引用后超过 500 字，未改动原说明。';
              return;
            }
            note.value = next;
            note.dispatchEvent(new Event('input', {bubbles:true}));
          }
          row.details.open = true;
          jump(field.key);
          note.focus();
        });
        head.append(copy);
        item.append(head, node('div', '', '核查提示 · ' + reason), evidence);
        result.append(item);
      });
    }
    input.addEventListener('input', () => result.replaceChildren());
    input.addEventListener('keydown', e => {
      if (e.key === 'Enter' && !e.isComposing) {
        e.preventDefault();
        suggest();
      }
    });
    search.append(input, button('查找', suggest));
    box.append(summary, text, search, result);
    return box;
  }

  // Convert the reviewer's two local wall times to one portable evidence note.
  // The reviewer decides whether the item is deficient, even across midnight.
  function timeHelper(mode, note) {
    const labels = {
      blood:['输血治疗结束', '医师记录综合评价'],
      report:['危急值出现', '临床科室获取'],
      course:['危急值出现', '病程记录处置'],
      running:['报告返回', '病程记录分析'],
    }[mode];
    const box = node('div', 'qcf-times');
    const output = node('span', 'qcf-help');
    output.setAttribute('role', 'status');
    const inputs = labels.map(label => {
      const wrap = node('label', 'qcf-help', label);
      const input = node('input');
      input.type = 'datetime-local';
      wrap.append(input);
      box.append(wrap);
      return input;
    });
    const use = button('写入说明', () => {
      const evidence = labels.map((label,i) => label + ' ' + inputs[i].value.replace('T',' ')).join('，');
      const revised = [note.value.trim(), evidence].filter(Boolean).join('\n');
      if (revised.length > note.maxLength) {
        output.textContent = '说明超过 500 字，未写入。';
        return;
      }
      note.value = revised;
      note.dispatchEvent(new Event('input', {bubbles:true}));
      inputs.forEach(input => { input.value = ''; });
      output.textContent = '时间已写入下方说明，请核实结论。';
      use.disabled = true;
    });
    use.disabled = true;
    function update() {
      const [start, end] = inputs.map(el => el.valueAsNumber);
      const minutes = (end - start) / 60000;
      use.disabled = !(minutes >= 0);
      if (Number.isNaN(minutes)) output.textContent = '';
      else if (minutes < 0) output.textContent = '结束早于开始，请核对时间。';
      else {
        const duration = Math.floor(minutes / 60) + ' 小时 ' + minutes % 60 + ' 分';
        const caution = mode === 'blood' && minutes > 1440 ? ' · 超过 24 小时'
          : mode === 'course' && inputs[0].value.slice(0,10) !== inputs[1].value.slice(0,10)
            ? ' · 跨日，请核查出现当日病程' : '';
        output.textContent = duration + caution;
      }
    }
    inputs.forEach(input => input.addEventListener('input', update));
    box.append(use, output);
    return box;
  }

  function mount(container, kind, catalog, answers, readonly=false) {
    const form = catalog[kind];
    const archive = kind === 'archive';
    const root = node('div', 'qcf-root');
    const rows = new Map();
    const groups = new Map();
    const counters = node('div', 'qcf-tools');
    const progress = node('strong', 'qcf-progress');
    progress.setAttribute('role', 'status');
    const desc = archive
      ? form.basis + ' · 七部分逐项检查，发现重度缺陷仍须查完。'
      : (kind === 'vte' || kind === 'path')
        ? '按本期院内表人工核查，请在说明中记录依据、版本及具体条目。本表不自动判分。'
        : '按当前任务核查，缺陷需记录事实和依据。专项结果不计入终末等级。';
    root.append(node('p', 'qcf-help', desc));

    function jump(key) {
      const row = rows.get(key);
      row.group.open = true;
      row.item.scrollIntoView({block:'center'});
      (readonly ? row.item : row.status).focus({preventScroll:true});
    }

    function needsReview(row) {
      if (!row.status.value || row.status.value === 'pending') return true;
      return row.status.value === 'fail' && (!row.note.value.trim() ||
        (row.count && (!row.count.value || !row.count.validity.valid)));
    }

    counters.append(progress);
    if (!readonly) {
      const next = button('下一项待核', () => {
        const unresolved = Array.from(rows.values()).find(needsReview);
        if (unresolved) {
          jump(unresolved.field.key);
          if (unresolved.status.value === 'fail') {
            unresolved.details.open = true;
            (unresolved.note.value.trim() ? unresolved.count : unresolved.note).focus();
          }
        }
      });
      counters.append(next);
    }
    root.append(counters);
    if (!readonly) root.append(lookup(form.fields, jump, rows));
    const nav = node('div', 'qcf-grid');
    if (archive) {
      const more = node('details', 'qcf-numbers');
      more.append(node('summary', '', '按编号定位 · 80 条'), nav);
      root.append(more);
    }

    function makeRow(field, index) {
      const key = field.key;
      const answer = answers?.[key] || {};
      if (!groups.has(field.group)) {
        const group = node('details', 'qcf-section');
        group.open = true;
        const heading = node('summary');
        const tally = node('span', 'qcf-group-progress');
        heading.append(field.group, tally);
        group.append(heading);
        groups.set(field.group, {group, tally});
        root.append(group);
      }
      const {group} = groups.get(field.group);
      const item = node('section', 'qcf-item');
      item.dataset.key = key;
      item.tabIndex = -1;
      const top = node('div', 'qcf-line');
      const name = (archive ? key : index + 1) + ' · ' + field.label;
      const label = node('strong', 'qcf-label', name);
      const status = accessible(node('select', 'qcf-status'), name + '检查结论');
      status.disabled = readonly;
      status.append(new Option('未查', ''));
      for (const [value, text] of Object.entries(statuses)) status.append(new Option(text, value));
      status.value = answer.status || '';
      top.append(label);
      if (field.tag) top.append(node('span', field.kind === 'heavy' ? 'qcf-severe' : 'qcf-rate', field.tag));
      top.append(status);
      item.append(top, node('p', 'qcf-requirement', field.text));
      let count;
      let countWrap;
      const manual = field.kind === 'judge';
      if (manual || field.kind === 'count') {
        countWrap = node('label', 'qcf-count', manual ? '酌扣分值（1–5 分）' : '缺陷数量（' + field.unit + '）');
        count = accessible(node('input'), name + (manual ? '酌扣分值' : '缺陷数量'));
        count.type = 'number';
        count.min = '1';
        count.step = '1';
        count.max = manual ? '5' : '999';
        count.disabled = readonly;
        count.value = answer.count ?? (manual ? '' : 1);
        countWrap.append(count);
        item.append(countWrap);
        count.addEventListener('input', refresh);
      }
      const details = node('details', 'qcf-evidence');
      const subtitle = node('summary');
      const note = accessible(node('textarea', 'qcf-note'), name + '核查说明');
      note.rows = 2;
      note.maxLength = 500;
      note.value = answer.note || '';
      note.addEventListener('input', refresh);
      note.disabled = readonly;
      note.placeholder = '写明核查事实、时间或依据位置，勿填患者身份信息';
      details.open = !!answer.note || answer.status === 'fail';
      details.append(subtitle);
      if (!readonly && field.timing) details.append(timeHelper(field.timing, note));
      if (!readonly && field.reasons?.length) {
        const phrases = node('div', 'qcf-tools qcf-phrases');
        for (const reason of field.reasons) {
          phrases.append(button(reason, () => {
            if (!note.value.split('。').includes(reason)) {
              const revised = note.value ? note.value + '。' + reason : reason;
              if (revised.length <= note.maxLength) {
                note.value = revised;
                note.dispatchEvent(new Event('input', {bubbles:true}));
              }
            }
            note.focus();
          }));
        }
        details.append(phrases);
      }
      details.append(note);
      item.append(details);
      group.append(item);
      const link = accessible(button(key, () => jump(key)), name);
      if (archive) nav.append(link);
      const row = {item, field, status, count, note, group, link, countWrap, subtitle, details};
      rows.set(key, row);
      status.addEventListener('change', () => {
        if (status.value === 'fail' || status.value === 'pending') details.open = true;
        refresh();
      });
    }

    function refresh() {
      let checked = 0, failed = 0, severe = 0, total = 0;
      for (const g of groups.values()) g.done = g.size = 0;
      for (const r of rows.values()) {
        const {field, count, status, link, item, subtitle, countWrap} = r;
        const fail = status.value === 'fail';
        const group = groups.get(field.group);
        group.size++;
        const done = !needsReview(r);
        if (done) { checked++; group.done++; }
        if (fail) {
          failed++;
          if (field.kind === 'heavy') severe++;
          if (archive) {
            const qty = count ? Number(count.value) : 1;
            if (!count || (count.value && count.validity.valid)) {
              total += field.kind === 'judge' ? qty : qty * field.value;
            }
          }
        }
        link.dataset.status = item.dataset.status = status.value;
        link.title = field.label + ' · ' + (statuses[status.value] || '未查');
        link.setAttribute('aria-label', field.key + ' · ' + link.title);
        if (countWrap) countWrap.hidden = !fail;
        subtitle.textContent = fail ? '缺陷事实及理由（必填）' :
          field.timing && !readonly ? '核对时间及说明' : '核查说明';
      }
      for (const g of groups.values()) g.tally.textContent = g.done + ' / ' + g.size;
      if (!readonly) counters.querySelector('button').disabled = checked === rows.size;
      progress.textContent = '已核 ' + checked + ' / ' + rows.size + ' · 缺陷 ' + failed +
        (archive ? ' · 暂计扣 ' + total + ' 分 · 重度 ' + severe + ' 项' : '');
    }

    form.fields.forEach(makeRow);
    refresh();
    container.replaceChildren(root);
    return () => {
      const values = {};
      for (const [key, r] of rows) {
        if (!r.status.value && !r.note.value.trim()) continue;
        const item = {status:r.status.value || 'pending', note:r.note.value.trim()};
        if (item.status === 'fail' && r.count) {
          if (!r.count.value && r.field.kind === 'count') throw new Error(r.field.label + '请填写缺陷数量');
          if (r.count.value) item.count = Number(r.count.value);
        }
        values[key] = item;
      }
      return values;
    };
  }

  if (typeof module !== 'undefined' && module.exports) module.exports = {suggestRules, runningAdvice};
  else window.QCForm = {mount, runningAdvice};
})();

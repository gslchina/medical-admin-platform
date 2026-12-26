// Synthetic lexical regression cases. These are not a medical accuracy study.
const {test} = require('node:test');
const assert = require('node:assert/strict');
const {suggestRules} = require('../qc_portal/static/forms.js');
const {rules} = require('../qc_portal/jiangsu.json');
const fields = rules.map(rule => ({...rule, key:String(rule.id), label:rule.title}));

test('checklist suggestion exposes the source reason and deduction unit', () => {
  for (const phrase of ['输血后缺疗效评价', '输血后未见效果评价记录']) {
    const {matches} = suggestRules(phrase, fields);
    const first = matches[0];
    assert.equal(first.field.key, '42');
    assert.equal(first.field.tag, '3分/项');
    assert.equal(first.reason, '缺输血后效果评价记录');
    assert.ok(first.matched.length);
    assert.ok(first.field.reasons.includes(first.reason));
    assert.equal(first.status, undefined);
    assert.equal(first.grade, undefined);
  }
});

test('differentiate a missing signature, missing document, and missing barcode', () => {
  for (const [phrase, key, reason] of [
    ['手术安全核查记录未签字', '52', /签字/],
    ['无手术记录', '53', /手术/],
    ['植入物条码没贴', '56', /条形码/],
    ['没有出院记录', '74', /出院记录/],
  ]) {
    const [first] = suggestRules(phrase, fields).matches;
    assert.equal(first.field.key, key);
    assert.equal(first.field.tag, '重度缺陷');
    assert.match(first.reason, reason);
  }
});

test('abstain for unclear, uncertain, resolved, normal and out-of-scope descriptions', () => {
  for (const phrase of [
    '', '输血', '缺签名', '病历记录不完整', '病历有问题', '无输血反应',
    '术前讨论是否缺失？', '可能缺医患沟通记录', '缺出院记录，已补齐',
    '出院记录完整', '输血后评价未见异常', '手术安全核查无缺陷', '体温正常',
  ]) {
    const result = suggestRules(phrase, fields);
    assert.deepEqual(result.matches, [], phrase);
    assert.ok(result.message);
  }
  assert.deepEqual(suggestRules('其他严重缺陷', fields.filter(f => f.key === '80')).matches, []);
});

test('rank only the provided checklist, never return a proposed terminal grade', () => {
  const items = [{key:'effect', kind:'check', tag:'', label:'综合评价内容', text:'疗效评价及处理'}];
  const snapshot = JSON.stringify(items);
  const {matches} = suggestRules('输血后缺疗效评价', items);
  assert.equal(matches.length, 1);
  assert.equal(matches[0].field.key, 'effect');
  assert.equal(matches[0].field.tag, '');
  assert.equal(JSON.stringify(items), snapshot);
  for (const [phrase, key] of [
    ['术者术前24小时未查看患者', '51'],
    ['术后3天内无上级医师查房', '57'],
    ['四级手术无多学科讨论', '49'],
    ['首程没有上级医师审签', '29'],
  ]) {
    const result = suggestRules(phrase, fields);
    assert.ok(result.matches.length <= 3);
    assert.equal(result.matches[0]?.field.key, key, phrase);
  }
});

test('running review distinguishes a timing issue, a content issue and an unresolved question', () => {
  const {runningAdvice} = require('../qc_portal/static/forms.js');
  for (const [text, key, reason, count] of [
    ['首次病程记录超时', '7', /首次病程/, 1],
    ['入院记录迟写', '7', /入院记录/, 1],
    ['入院12小时后才完成首次病程', '7', /首次病程/, 1],
    ['首次上级医师查房记录超时', '31', /48小时/, 1],
    ['两次医患沟通记录过于简单', '70', /简单/, 2],
    ['第2次医患沟通记录过于简单', '70', /简单/, 1],
    ['2袋输血后缺疗效评价', '42', /效果评价/, 1],
  ]) {
    const first = runningAdvice(text, fields).matches[0];
    assert.equal(first?.field.key, key, text);
    assert.match(first.reason, reason);
    assert.equal(first.count, count);
  }
  for (const text of ['首次病程没有超时','首次病程未到期','上级医师查房记录暂时调不出',
    '可能缺出院记录','两次医患沟通记录未见异常','首次病程是否迟写？','首次病程在规定时间内完成',
    '入院8小时后才完成首次病程','入院6小时后才完成首次病程','首次查房记录未见超时']) {
    assert.deepEqual(runningAdvice(text, fields).matches, [], text);
  }
});

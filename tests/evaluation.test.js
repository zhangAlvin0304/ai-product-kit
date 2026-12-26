'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const { sample, validate, blank, assess, report, metrics } = require('../app/core');
const { spawnSync } = require('node:child_process');
const path = require('node:path');

test('高风险错例独立阻断，即使候选一致率超过目标', () => {
  const p = validate(sample()),
    x = assess(p);
  assert.equal(x.a.match, 7);
  assert.equal(x.b.match, 10);
  assert.equal(x.b.missed, 1);
  assert.equal(x.b.high, 3);
  assert.equal(x.b.cost, 12.5);
  assert.equal(x.b.latency, 1680);
  assert.equal(x.b.coverage, 75);
  assert.equal(x.b.auto, 9);
  assert.equal(x.state, '暂停发布');
  assert.equal(x.rules.filter((row) => !row[1]).length, 1);
});
test('演示数据修正后也不能批准上线', () => {
  const p = sample();
  p.items[1].b.label = p.review;
  p.checks.fill(true);
  const result = assess(p);
  assert.equal(result.ready, true);
  assert.equal(result.complete, true);
  assert.equal(result.state, '仅供演示');
});
test('空样本不把无数据当作零风险，零自动覆盖时准确率为空', () => {
  const empty = assess(validate(blank()));
  assert.equal(empty.b.accuracy, null);
  assert.equal(empty.b.latency, null);
  assert.equal(empty.ready, false);
  const p = sample();
  p.items.forEach((r) => {
    r.b.label = p.review;
  });
  assert.equal(metrics(p, 'b').precision, null);
  assert.equal(metrics(p, 'b').coverage, 0);
});
test('缺少高风险样本时，不允许仅依赖总分通过', () => {
  const p = sample();
  p.items = p.items.filter((r) => r.expected !== p.review);
  p.limits.minimum = 1;
  const x = assess(p);
  assert.equal(x.b.recall, null);
  assert.equal(x.state, '待补证据');
});
test('P95 采用最近秩。20 次里最大值不影响第 19 位', () => {
  const p = sample();
  p.items = Array.from({ length: 20 }, (_, i) => ({
    ...p.items[0],
    id: 'Q' + i,
    b: { label: '物流', ms: 20 - i, yuan: 0 },
  }));
  assert.equal(metrics(validate(p), 'b').latency, 19);
});
test('拒绝重复样本、空标签、负值和无法比较的输入', () => {
  for (const f of [
    (p) => (p.items[0].id = 'T02'),
    (p) => (p.items[0].a.label = ' '),
    (p) => (p.items[0].b.yuan = -1),
    (p) => (p.items[1].b.ms = NaN),
    (p) => (p.limits.accuracy = 110),
    (p) => (p.demo = 'false'),
  ]) {
    const p = sample();
    f(p);
    assert.throws(() => validate(p));
  }
});
test('真实项目还需责任人和人工确认，结果只到灰度评审', () => {
  const p = sample();
  p.demo = false;
  p.items[1].b.label = p.review;
  p.owner = '';
  assert.equal(assess(p).state, '待人工确认');
  p.owner = '测试负责人';
  assert.equal(assess(p).state, '待人工确认');
  p.checks.fill(true);
  assert.equal(assess(p).state, '可提交灰度评审');
});
test('评审报告不包含工单原文，错例可以按编号追踪', () => {
  const p = sample();
  p.items[1].text = 'private-ticket-content';
  const s = report(p);
  assert.doesNotMatch(s, /private-ticket-content/);
  assert.match(s, /T02/);
});
test('命令行分别标识条件阻断和参数错误', () => {
  function run(mode) {
    return spawnSync(
      process.execPath,
      [path.resolve(__dirname, '../tools/evaluate.js'), '--demo', mode],
      { encoding: 'utf8' },
    );
  }
  assert.equal(run('--check').status, 1);
  assert.equal(run('--invalid').status, 2);
  assert.equal(JSON.parse(run('--json').stdout).b.match, 10);
});
test('新项目默认只需一个方案，按风险开关选择准入规则', () => {
  const p = {
    ...sample(),
    mode: 'single',
    riskEnabled: false,
    demo: false,
    baseline: '',
    review: '',
    checks: [true, true, true, true],
  };
  p.items = p.items.map(({ a, ...r }) => r);
  const s = validate(p);
  assert.equal(assess(s).a, null);
  assert.equal(assess(s).state, '可提交灰度评审');
  assert.doesNotMatch(report(s).split('## 评测结果')[1], /高风险漏转|人工复核标签|基线 \|/);
  s.riskEnabled = true;
  s.review = '需拦截';
  assert.equal(assess(s).state, '待补证据');
  s.items[0].expected = s.review;
  assert.equal(assess(s).state, '暂停发布');
});
test('旧配对项目保留风险门槛，不静默舍弃 A 列', () => {
  const p = sample();
  delete p.mode;
  delete p.riskEnabled;
  assert.equal(assess(validate(p)).state, '暂停发布');
  assert.throws(() => validate({ ...p, mode: 'single', riskEnabled: false }));
  assert.equal(blank().mode, 'single');
  assert.equal(blank().riskEnabled, false);
});

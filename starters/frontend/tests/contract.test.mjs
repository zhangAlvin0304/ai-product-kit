import test from 'node:test';
import assert from 'node:assert/strict';
import { allowed, events } from '../app/contract.mjs';
test('route isolation', () => {
  for (const path of ['../history', 'history/abc', 'history?user=2', 'https://outside', 'login'])
    assert.equal(allowed('GET', path), false);
  assert.ok(allowed('GET', 'history'));
  assert.ok(allowed('GET', 'contract'));
  assert.ok(allowed('POST', 'jobs'));
  for (const path of ['generate', 'stream']) {
    assert.equal(allowed('POST', path), false);
    assert.ok(allowed('POST', path, path));
  }
});
test('stream packets across byte boundaries', async () => {
  const stream = new ReadableStream({
    start(c) {
      for (const b of new TextEncoder().encode('event: done\r\ndata: {"value":"完成"}\r\n\r\n'))
        c.enqueue(Uint8Array.of(b));
      c.close();
    },
  });
  const arr = [];
  for await (const e of events(stream)) arr.push(e);
  assert.deepEqual(arr, [{ kind: 'done', body: { value: '完成' } }]);
});

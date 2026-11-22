// node --test tools/research/mcp-panel/test/ : the pure parts of the generic crawl
// (tools/research/mcp-ui-crawl-check), rule project.web-ui-is-covered-end-to-end. The crawl itself
// drives Chrome against a disposable stack; these prove the choices it makes without one.
import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { sample, unavailable, order, representatives, isolation } from '../../mcp-ui-crawl-check';

const field = (o) => ({ type: 'text', value: '', min: '', max: '', step: '', maxLength: -1, tagName: 'INPUT', ...o });

test('a field is filled with a value it accepts and does not hold yet', () => {
  assert.equal(sample(field({ type: 'number', min: '0', max: '10', value: '' })), '1');
  // The value it holds already would change nothing, and Apply would never be enabled.
  assert.equal(sample(field({ type: 'number', min: '0', max: '10', value: '1' })), '0');
  assert.equal(sample(field({ type: 'number', min: '-1', max: '5', step: '1', value: '0' })), '-1');
  assert.equal(sample(field({ type: 'range', min: '5', max: '5', value: '5' })), '5', 'one value only: that one');
  assert.equal(sample(field({ value: 'crawl' })), 'crawl2');
  assert.equal(sample(field({ maxLength: 2, value: 'x' })), 'y');
  assert.equal(sample(field({ type: 'url' })), 'https://example.org/');
});

test('a control is BLOCKED only for a reason the page shows: one option, or a visible data-unavailable', () => {
  const opts = (n) => Array.from({ length: n }, () => ({ disabled: false }));
  const sel = (n) => ({ tagName: 'SELECT', options: opts(n), closest: () => null });
  assert.equal(unavailable(sel(1)), 'one option: nothing to choose');
  assert.equal(unavailable(sel(3)), null, 'a select with a choice waits for its enabler, or is UNREACHED');
  const why = 'needs the WebAssembly client';
  const inside = { tagName: 'BUTTON', closest: () => ({ dataset: { unavailable: why } }) };
  globalThis.document = { body: { innerText: `The client is not built: ${why}.` } };
  assert.equal(unavailable(inside), why);
  globalThis.document = { body: { innerText: 'nothing said' } };
  assert.equal(unavailable(inside), null, 'a reason the person cannot read is no reason');
  delete globalThis.document;
});

test('controls that end something run last; one representative stands for a pattern', () => {
  const items = [{ label: 'Stop', pattern: 'a' }, { label: 'Run', pattern: 'b' }, { label: 'Run', pattern: 'b' }];
  assert.deepEqual(order(items).map((i) => i.label), ['Run', 'Run', 'Stop']);
  assert.deepEqual(representatives(items).map((i) => [i.pattern, i.siblings]), [['a', 0], ['b', 1]]);
});

test('a panel is crawled only when it is alone: its own store directory and its own registry', async () => {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'crawl-iso-'));
  const own = path.join(dir, 'panel-8881.duckdb');
  fs.writeFileSync(own, '');
  const panel = 'http://127.0.0.1:8881';
  const answers = (instances) => async (u) => (u.endsWith('/api/status') ? { store: own } : { registry: '/r', instances });
  const mine = [{ kind: 'panel', url: `${panel}/` }, { kind: 'server', name: 'server-8782', via: panel }];
  assert.equal(await isolation(panel, answers(mine)), null);
  assert.match(await isolation(panel, answers([...mine, { kind: 'panel', name: 'panel-8800', url: 'http://127.0.0.1:8800' }])), /panel-8800.*PRISMATIC_MCP_REGISTRY/);
  fs.writeFileSync(path.join(dir, 'panel-8800.duckdb'), '');
  assert.match(await isolation(panel, answers(mine)), /1 other store.*PRISMATIC_STORE_DIR/);
  assert.match(await isolation(panel, async () => { throw new Error('refused'); }), /does not answer/);
  fs.rmSync(dir, { recursive: true });
});

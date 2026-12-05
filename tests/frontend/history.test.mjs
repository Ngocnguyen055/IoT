import test from 'node:test';
import assert from 'node:assert/strict';
import {mountHistory} from '../../frontend/static/js/history.js';
import {LoginRequiredError} from '../../frontend/static/js/api.js';
import {documentFixture} from './helpers.mjs';

const response = (changes = {}) => ({items: [{id: 90, ts: 1000, device_id: 'ngoc-01', event: 'button', bpm: 0, spo2: null, battery_pct: 0, lat: 0, lon: 0}],
  pagination: {snapshot: 90, has_unresolved: true, has_previous: false, has_next: true, next_before: 52, previous_after: null}, ...changes});
function fixture(alerts, resolveAlert, resolveAllAlerts) {
  const root = documentFixture('history.html');
  const controller = mountHistory({root, api: {alerts, resolveAlert, resolveAllAlerts}});
  return {root, controller, element: id => root.getElementById(id)};
}

test('history renders stored measurements, zero coordinates and safe device text', async () => {
  const data = response();
  data.items[0].device_id = '<img src=x onerror=alert(1)>';
  const {controller, element} = fixture(async () => data);
  await controller.refresh();
  const cells = element('historyRows').children[0].children;
  assert.equal(cells[1].textContent, 'Nhấn nút SOS');
  assert.equal(cells[2].textContent, '<img src=x onerror=alert(1)>');
  assert.equal(cells[2].children.length, 0);
  assert.equal(cells[3].textContent, '0 BPM');
  assert.equal(cells[4].textContent, '—');
  assert.equal(cells[5].textContent, '0 %');
  assert.equal(cells[6].textContent, '0.00000, 0.00000');
  assert.equal(cells[7].children[0].children[0].textContent, 'Chưa xử lý');
  assert.equal(cells[1].children[0].href, '/?event=90#eventLocation');
  assert.equal(cells[6].children[0].href, '/?event=90#eventLocation');
  assert.equal(element('historyPrevious').disabled, true);
  assert.equal(element('historyNext').disabled, false);
});

test('history updates the resolved row and retains the page and scroll position', async () => {
  const requests = [];
  const item = {id: 50, ts: 700, device_id: 'ngoc-01', event: 'low_spo2', spo2: 90};
  const {controller, element} = fixture(async ({before}) => before ? response({items: [item],
    pagination: {snapshot: 90, has_unresolved: true, has_previous: true, has_next: false, previous_after: 50}}) : response(), async (id, snapshot) => {
    requests.push([id, snapshot]);
    if (requests.length === 1) throw new Error('Mất mạng');
    return {item: {...item, resolved_at: 1005}, has_unresolved: false};
  });
  await controller.refresh();
  await element('historyNext').emit('click');
  element('historyTable').scrollTop = 140;
  const row = element('historyRows').children[0];
  const [badge, button, error] = row.children[7].children[0].children;
  assert.equal(badge.textContent, 'Chưa xử lý');
  await button.emit('click');
  assert.equal(error.textContent, 'Mất mạng');
  assert.equal(error.hidden, false);
  assert.equal(button.disabled, false);
  await button.emit('click');
  assert.deepEqual(requests, [[50, 90], [50, 90]]);
  assert.equal(badge.textContent, 'Đã xử lý');
  assert.equal(button.hidden, true);
  assert.equal(error.hidden, true);
  assert.equal(element('historyRows').children[0], row);
  assert.equal(element('historyPage').textContent, 'Trang 2');
  assert.equal(element('historyTable').scrollTop, 140);
  assert.equal(element('historyResolveAll').disabled, true);
});

test('next and previous use server cursors; refresh starts at the newest page', async () => {
  const calls = [];
  const first = response();
  const second = response({pagination: {snapshot: 90, has_previous: true, has_next: false, previous_after: 50, next_before: null}});
  const results = [first, second, first, first];
  const {controller, element} = fixture(async parameters => { calls.push(parameters); return results.shift(); });
  await controller.refresh();
  await element('historyNext').emit('click');
  assert.equal(element('historyPage').textContent, 'Trang 2');
  assert.equal(element('historyNext').disabled, true);
  await element('historyPrevious').emit('click');
  assert.equal(element('historyPage').textContent, 'Trang 1');
  await element('historyRefresh').emit('click');
  assert.deepEqual(calls, [{}, {snapshot: 90, before: 52}, {snapshot: 90, after: 50}, {}]);
});

test('history search keeps calendar filters across paging, refresh and bulk resolution', async () => {
  const loads = [], saves = [];
  const {controller, element} = fixture(async parameters => {
    loads.push(parameters);
    return response({pagination: {...response().pagination, filtered: parameters.q != null}});
  }, undefined, async (snapshot, filters) => {
    saves.push({snapshot, ...filters});
    return {resolved: 2};
  });
  await controller.refresh();
  const date = element('historyDate');
  assert.equal(date.hidden, true);
  element('historyPeriodButton').focus = () => {};
  element('historySearch').value = ' SOS ';
  const timestamp = (month, day, year = 2026) => new Date(year, month - 1, day).getTime() / 1000;
  for (const [period, since, until] of [
    ['day', timestamp(12, 5), timestamp(12, 6)],
    ['week', timestamp(11, 30), timestamp(12, 7)],
    ['month', timestamp(2, 1), timestamp(3, 1)],
    ['year', timestamp(1, 1), timestamp(1, 1, 2027)],
  ]) {
    date.value = '2026-12-05';
    element('historyPeriod').value = period;
    await element('historyPeriod').emit('change');
    assert.equal(date.hidden, period !== 'day');
    assert.equal(date.disabled, period !== 'day');
    const picker = element('historyPeriodPicker');
    const options = element('historyPeriodChoices').children;
    assert.equal(picker.hidden, period === 'day');
    if (period === 'week') {
      assert.deepEqual(options[1].children.map(day => day.textContent), ['30', '1', '2', '3', '4', '5', '6']);
      await options[1].emit('click');
    } else if (period === 'month') {
      assert.equal(options.length, 12);
      await options[1].emit('click');
    } else if (period === 'year') {
      await options.find(option => option.textContent === '2026').emit('click');
    }
    await element('historySearchForm').emit('submit');
    assert.deepEqual(loads.at(-1), {q: 'SOS', since, until});
  }

  const filters = loads.at(-1);
  await element('historyNext').emit('click');
  assert.deepEqual(loads.at(-1), {...filters, snapshot: 90, before: 52});
  await element('historyRefresh').emit('click');
  assert.deepEqual(loads.at(-1), filters);
  assert.match(element('historyResolveDescription').textContent, /khớp bộ lọc/);
  const dialog = element('historyResolveDialog');
  dialog.returnValue = 'resolve';
  await dialog.emit('close');
  assert.deepEqual(saves, [{snapshot: 90, ...filters}]);
  await element('historyClearSearch').emit('click');
  assert.deepEqual(loads.at(-1), {});
  assert.equal(date.hidden, true);
  assert.equal(element('historyPeriodPicker').hidden, true);
  assert.equal(element('historyClearSearch').hidden, true);
});

test('bulk resolution requires confirmation and refreshes the same snapshot and page', async () => {
  const loads = [], saves = [];
  let finish, resolved = false, newEvent = false;
  const item = {id: 50, ts: 700, device_id: 'ngoc-01', event: 'button'};
  const bulk = snapshot => {
    saves.push(snapshot);
    return new Promise(resolve => { finish = resolve; });
  };
  const {controller, element} = fixture(async parameters => {
    loads.push(parameters);
    return parameters.before ? response({items: [resolved ? {...item, resolved_at: 1010} : item],
      pagination: {snapshot: 90, has_unresolved: !resolved, has_previous: true, has_next: false, previous_after: 50}})
      : response({pagination: {...response().pagination, snapshot: newEvent ? 91 : 90, has_unresolved: !resolved || newEvent}});
  }, undefined, bulk);
  const button = element('historyResolveAll');
  const dialog = element('historyResolveDialog');
  dialog.showModal = () => { dialog.open = true; };
  function closeDialog(value) {
    dialog.open = false;
    dialog.returnValue = value;
    return dialog.emit('close');
  }

  assert.equal(button.disabled, true);
  await controller.refresh();
  await element('historyNext').emit('click');
  element('historyTable').scrollTop = 140;
  assert.equal(button.disabled, false);
  await button.emit('click');
  assert.equal(dialog.open, true);
  assert.deepEqual(saves, []);
  await closeDialog('cancel');
  assert.deepEqual(saves, []);
  await button.emit('click');
  const operation = closeDialog('resolve');
  assert.equal(button.disabled, true);
  assert.deepEqual(saves, [90]);
  resolved = true;
  finish({resolved: 6});
  await operation;
  assert.deepEqual(loads, [{}, {snapshot: 90, before: 52}, {snapshot: 90, before: 52}]);
  assert.equal(element('historyPage').textContent, 'Trang 2');
  assert.equal(element('historyTable').scrollTop, 140);
  assert.equal(element('historyNotice').textContent, 'Đã xử lý 6 sự kiện.');
  assert.equal(element('historyRows').children[0].children[7].children[0].children[0].textContent, 'Đã xử lý');
  assert.equal(button.disabled, true);
  await button.emit('click');
  assert.equal(dialog.open, false);
  newEvent = true;
  await element('historyRefresh').emit('click');
  assert.equal(button.disabled, false);
  await button.emit('click');
  assert.equal(dialog.returnValue, '');
  await closeDialog('');
  assert.deepEqual(saves, [90]);
});

test('history event labels use the stored health measurement and preserve missing values', async () => {
  const data = response({items: [
    {id: 90, ts: 1000, device_id: 'ngoc-01', event: 'high_bpm', bpm: 142, spo2: 98, lat: null, lon: null},
    {id: 89, ts: 900, device_id: 'ngoc-01', event: 'low_spo2', bpm: 82, spo2: 88, lat: null, lon: null},
    {id: 88, ts: 800, device_id: 'ngoc-01', event: 'high_bpm', bpm: null, lat: null, lon: null},
  ]});
  const {controller, element} = fixture(async () => data);
  await controller.refresh();
  const rows = element('historyRows').children;
  assert.equal(rows[0].children[1].textContent, 'Khẩn cấp · Nhịp tim cao · 142 BPM');
  assert.match(rows[0].children[1].children[0].className, /\bdanger\b/);
  assert.equal(rows[0].children[3].textContent, '142 BPM');
  assert.equal(rows[1].children[1].textContent, 'Khẩn cấp · SpO₂ thấp · 88%');
  assert.match(rows[1].children[1].children[0].className, /\bdanger\b/);
  assert.equal(rows[1].children[4].textContent, '88 %');
  assert.equal(rows[2].children[1].textContent, 'Cảnh báo BPM trên ngưỡng');
  assert.equal(rows[2].children[3].textContent, '—');
});

test('overlapping clicks share one request and failures preserve the current page', async () => {
  let resolve, requests = 0;
  const {controller, element} = fixture(() => {
    requests++;
    return new Promise(done => { resolve = done; });
  });
  const pending = controller.refresh();
  assert.equal(controller.refresh(), pending);
  assert.equal(element('historyRefresh').disabled, true);
  resolve(response());
  await pending;
  assert.equal(requests, 1);
  const next = element('historyNext').emit('click');
  resolve(Promise.reject(new Error('Mất mạng')));
  await next;
  assert.equal(element('historyPage').textContent, 'Trang 1');
  assert.equal(element('historyRows').children.length, 1);
  assert.equal(element('historyNext').disabled, false);
  assert.match(element('historyNotice').textContent, /Mất mạng/);
});

test('empty history disables navigation; login redirects do not display generic errors', async () => {
  const {controller, element} = fixture(async () => response({items: [], pagination: {snapshot: 0, has_previous: false, has_next: false}}));
  await controller.refresh();
  assert.match(element('historyRows').textContent, /Chưa có cảnh báo/);
  assert.equal(element('historyNext').disabled, true);
  assert.equal(element('historyPrevious').disabled, true);
  const expired = fixture(async () => { throw new LoginRequiredError(); });
  await expired.controller.refresh();
  assert.equal(expired.element('historyNotice').className, 'notice');
});

import test from 'node:test';
import assert from 'node:assert/strict';
import {createAlertsView, eventLabel, eventStyle} from '../../frontend/static/js/alerts.js';
import {createDashboardController, createDashboardView} from '../../frontend/static/js/dashboard.js';
import {documentFixture, statusFixture} from './helpers.mjs';

test('dashboard alert labels use each saved event measurement instead of the current readings', async () => {
  const root = documentFixture();
  const data = statusFixture();
  data.alerts = [
    {id: 1, ts: 900, event: 'high_bpm', bpm: 138, spo2: 97, lat: 0, lon: 0},
    {id: 2, ts: 800, event: 'low_spo2', bpm: 83, spo2: 86.5, lat: null, lon: null},
  ];
  const selected = [];
  const controller = createDashboardController({
    api: {status: async () => data},
    view: createDashboardView(root),
    alerts: createAlertsView(root, {onSelect: item => selected.push(item)}),
    location: {render() {}},
    tracking: {async refresh() {}},
  });
  await controller.refresh();
  assert.equal(root.getElementById('bpm').textContent, '72');
  assert.equal(root.getElementById('spo2').textContent, '98');
  let buttons = root.getElementById('alerts').children.map(row => row.children[0]);
  assert.equal(buttons[0].children[0].textContent, 'Khẩn cấp · Nhịp tim cao · 138 BPM');
  assert.equal(buttons[1].children[0].textContent, 'Khẩn cấp · SpO₂ thấp · 86.5%');
  const located = buttons[0].children[1].children[0];
  const unlocated = buttons[1].children[1].children[0];
  assert.equal(located.textContent, 'Có tọa độ');
  assert.equal(located.className, 'location-tag current');
  assert.equal(unlocated.textContent, 'Chưa có tọa độ');
  assert.equal(unlocated.className, 'location-tag none');
  await buttons[0].emit('click');
  assert.equal(selected[0], data.alerts[0]);
  data.latest.bpm = 75;
  data.latest.spo2 = 99;
  await controller.refresh();
  buttons = root.getElementById('alerts').children.map(row => row.children[0]);
  assert.equal(buttons[0].children[0].textContent, 'Khẩn cấp · Nhịp tim cao · 138 BPM');
  assert.equal(buttons[1].children[0].textContent, 'Khẩn cấp · SpO₂ thấp · 86.5%');
});

test('quick resolution applies to the clicked alert and survives a dashboard refresh', async () => {
  const root = documentFixture();
  const selected = [], requests = [];
  let finish;
  const alert = {id: 1, ts: 900, event: 'high_bpm', bpm: 138};
  const view = createAlertsView(root, {onSelect: item => selected.push(item), resolveAlert: id => {
    requests.push(id);
    return new Promise(resolve => { finish = resolve; });
  }});
  const rows = root.getElementById('alerts');
  view.render([alert]);
  const button = rows.children[0].children[1].children[1];
  const saving = button.emit('click');
  assert.equal(button.disabled, true);
  await button.emit('click');
  view.render([{id: 2, event: 'button', ts: 910}, alert]);
  const [badge, replacementButton] = rows.children[1].children[1].children;
  assert.equal(replacementButton.disabled, true);
  assert.deepEqual(requests, [1]);
  assert.deepEqual(selected, []);
  finish({...alert, resolved_at: 930});
  await saving;
  assert.equal(badge.textContent, 'Đã xử lý');
  assert.equal(badge.hidden, false);
  assert.equal(replacementButton.hidden, true);
  assert.equal(rows.children[0].children[1].children[1].hidden, false);
});

test('legacy alerts use their own saved measurement and a saved severity takes priority', () => {
  assert.equal(eventStyle({event: 'high_bpm', bpm: 115, spo2: 89}), ' warning');
  assert.equal(eventStyle({event: 'high_bpm', bpm: 120, severity: null}), ' warning');
  assert.equal(eventStyle({event: 'high_bpm', bpm: 214, severity: null}), ' danger');
  assert.equal(eventStyle({event: 'high_bpm', bpm: 214, severity: 'warning'}), ' warning');
  assert.equal(eventStyle({event: 'low_spo2', spo2: 89}), ' danger');
  assert.equal(eventStyle({event: 'low_spo2', spo2: 92}), ' danger');
  assert.equal(eventStyle({event: 'low_spo2', spo2: 93}), ' warning');
  assert.equal(eventStyle({event: 'low_spo2', spo2: null}), ' warning');
  assert.equal(eventStyle({event: 'low_bpm', bpm: 39}), ' danger');
  assert.equal(eventStyle({event: 'low_bpm', bpm: 40}), ' warning');
  assert.equal(eventStyle({event: 'low_bpm', bpm: 0}), ' warning');
  assert.equal(eventStyle({event: 'button'}), ' danger');
  assert.equal(eventStyle({event: 'remote', bpm: 214, spo2: 89}), '');
});

test('missing measurements never become zero or borrow the other measurement', () => {
  assert.equal(eventLabel({event: 'high_bpm', bpm: null, spo2: 98}), 'Cảnh báo BPM trên ngưỡng');
  assert.equal(eventLabel({event: 'low_spo2', bpm: 140}), 'Cảnh báo SpO₂ thấp');
  assert.equal(eventLabel({event: 'high_bpm', bpm: 0}), 'Cảnh báo BPM trên ngưỡng · 0 BPM');
  assert.equal(eventLabel({event: 'button', bpm: 140, spo2: 85}), 'Nhấn nút SOS');
  assert.equal(eventLabel({event: 'remote', bpm: 140}), 'Yêu cầu định vị từ website');
});

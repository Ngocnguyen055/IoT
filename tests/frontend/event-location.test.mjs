import test from 'node:test';
import assert from 'node:assert/strict';
import {createAlertsView} from '../../frontend/static/js/alerts.js';
import {createEventLocation} from '../../frontend/static/js/event-location.js';
import {createMapView} from '../../frontend/static/js/map.js';
import {LoginRequiredError} from '../../frontend/static/js/api.js';
import {documentFixture, leafletFixture} from './helpers.mjs';

const event = (changes = {}) => ({id: 12, event: 'button', device_id: 'ngoc-01', ts: 1000, lat: 0, lon: 0, ...changes});

function fixture({api = {}, search = '', withMap = true} = {}) {
  const root = documentFixture(), leaflet = leafletFixture();
  const map = createMapView(root, withMap ? leaflet.leaflet : null);
  const selection = createEventLocation({root, api, map, search});
  return {root, ...leaflet, map, selection, element: id => root.getElementById(id)};
}

test('clicking an alert shows its recorded coordinates without moving them with live GPS', async () => {
  const {root, selection, map, calls, element} = fixture();
  const selected = event({device_id: '<img src=x onerror=alert(1)>'});
  const alerts = createAlertsView(root, {onSelect: item => selection.select(item)});
  alerts.render([selected]);
  const button = element('alerts').children[0].children[0];
  assert.equal(button.tagName, 'button');
  await button.emit('click');
  assert.equal(element('eventLocation').hidden, false);
  assert.match(element('eventLocationMessage').textContent, /0\.000000, 0\.000000/);
  assert.match(element('eventGoogleMaps').href, /0\.000000%2C%200\.000000/);
  assert.equal(element('eventGoogleMaps').hidden, false);
  const views = calls.views.length;
  map.setPosition({lat: 21, lon: 105, ts: 2000});
  assert.equal(calls.views.length, views);
  assert.deepEqual(calls.markers[0].position, [21, 105]);
  assert.deepEqual(calls.circleLayers[0].position, [0, 0]);
  const popup = calls.circleLayers[0].popup;
  assert.match(popup.children[1].textContent, /^\d{1,2}:\d{2}:\d{2}, \d{1,2}\/\d{1,2}\/\d{4} • /);
  const [separator, deviceName] = popup.children[1].children;
  assert.equal(separator.className, 'event-map-popup-separator');
  assert.equal(separator.textContent.trim(), '•');
  assert.equal(deviceName.textContent, selected.device_id);
  assert.equal(deviceName.children.length, 0);
  assert.equal(popup.children[2].textContent, '0.000000, 0.000000');
  assert.equal(calls.circleLayers[0].popupOpen, true);
});

test('events without GPS explain the missing location and never reuse the latest position', () => {
  const {selection, map, calls, element} = fixture();
  map.setPosition({lat: 21, lon: 105, ts: 2000});
  selection.select(event());
  const selectedPin = calls.circleLayers[0], views = calls.views.length;
  selection.select(event({id: 13, lat: null, lon: null}));
  assert.equal(selectedPin.removed, true);
  assert.equal(calls.circleLayers.length, 1);
  assert.equal(calls.views.length, views);
  assert.match(element('eventLocationMessage').textContent, /Chưa có tọa độ/);
  assert.equal(element('eventGoogleMaps').hidden, true);
  assert.deepEqual(calls.markers[0].position, [21, 105]);
});

test('health event details show the measurement and PPG quality saved with the selected event', () => {
  const {selection, calls, element} = fixture();
  selection.select(event({event: 'high_bpm', bpm: 145, spo2: 98, signal_quality: 'noisy'}));
  assert.equal(element('eventLocationTitle').textContent, 'Khẩn cấp · Nhịp tim cao · 145 BPM');
  assert.equal(calls.circleLayers[0].popup.children[0].textContent, 'Khẩn cấp · Nhịp tim cao · 145 BPM');
  assert.equal(element('eventSignalQuality').hidden, false);
  assert.equal(element('eventSignalQualityText').textContent, 'Tín hiệu có nhiễu');
  selection.select(event({event: 'low_spo2', bpm: 80, spo2: 87, signal_quality: 'clean'}));
  assert.equal(element('eventLocationTitle').textContent, 'Khẩn cấp · SpO₂ thấp · 87%');
  assert.equal(calls.circleLayers[1].popup.children[0].textContent, 'Khẩn cấp · SpO₂ thấp · 87%');
  assert.equal(element('eventSignalQualityText').textContent, 'Tín hiệu ổn định');
  selection.select(event({event: 'low_bpm', bpm: 38, lat: null, lon: null}));
  assert.equal(element('eventSignalQuality').hidden, false);
  assert.equal(element('eventSignalQualityText').textContent, 'Chưa có kết quả');
  selection.select(event({event: 'remote'}));
  assert.equal(element('eventSignalQuality').hidden, true);
});

test('history links load a single original event even if it is absent from the home list', async () => {
  const requested = [];
  const {selection, calls, element} = fixture({search: '?event=42', api: {alert: async id => {
    requested.push(id);
    return {item: event({id: 42, device_id: 'saved-device-42', event: 'low_bpm', signal_quality: 'clean'})};
  }}});
  await selection.openLinked();
  assert.deepEqual(requested, ['42']);
  assert.match(element('eventLocationTime').textContent, /saved-device-42/);
  assert.equal(element('eventSignalQuality').hidden, false);
  assert.equal(element('eventSignalQualityText').textContent, 'Tín hiệu ổn định');
  assert.equal(calls.circleLayers.length, 1);
});

test('closing a pending event or choosing another event prevents a late response replacing it', async () => {
  let resolve;
  const first = fixture({search: '?event=42', api: {alert: () => new Promise(done => { resolve = done; })}});
  const loading = first.selection.openLinked();
  await first.element('closeEventLocation').emit('click');
  resolve({item: event({id: 42})});
  await loading;
  assert.equal(first.element('eventLocation').hidden, true);
  assert.equal(first.calls.circleLayers.length, 0);
  const second = fixture({search: '?event=42', api: {alert: () => new Promise(done => { resolve = done; })}});
  const pending = second.selection.openLinked();
  second.selection.select(event({id: 55, event: 'low_spo2'}));
  resolve({item: event({id: 42})});
  await pending;
  assert.equal(second.element('eventLocationTitle').textContent, 'Cảnh báo SpO₂ thấp');
  assert.equal(second.calls.circleLayers.length, 1);
});

test('lookup failures and malformed links show local errors; authentication redirect stays separate', async () => {
  const failed = fixture({search: '?event=999', api: {alert: async () => { throw new Error('Không tìm thấy sự kiện.'); }}});
  await failed.selection.openLinked();
  assert.match(failed.element('eventLocationMessage').textContent, /Không tìm thấy/);
  assert.equal(failed.element('eventGoogleMaps').hidden, true);
  const invalid = fixture({search: '?event=1e3'});
  await invalid.selection.openLinked();
  assert.match(invalid.element('eventLocationMessage').textContent, /không hợp lệ/);
  const expired = fixture({search: '?event=42', api: {alert: async () => { throw new LoginRequiredError(); }}});
  await expired.selection.openLinked();
  assert.match(expired.element('eventLocationMessage').textContent, /Đang đọc/);
});

test('event coordinates remain available through Google Maps when Leaflet cannot load', () => {
  const {selection, element} = fixture({withMap: false});
  selection.select(event());
  assert.match(element('eventLocationMessage').textContent, /Bản đồ chưa tải được/);
  assert.equal(element('eventGoogleMaps').hidden, false);
});

test('cached older HTML without the event panel does not break the dashboard', async () => {
  const selection = createEventLocation({root: documentFixture('login.html'), api: {}, map: {}, search: '?event=12'});
  selection.select(event());
  await selection.openLinked();
});

test('SOS waveform can arrive later and is drawn from stored samples for the selected SOS', async () => {
  let waveform = null;
  const requested = [], line = [];
  const {selection, element} = fixture({api: {sosWaveform: async id => {
    requested.push(id);
    return {waveform};
  }}});
  const chart = element('sosWaveformChart');
  Object.assign(chart, {width: 640, height: 220, getContext: () => ({
    clearRect() {}, fillText() {}, beginPath() {}, moveTo() {}, stroke() {},
    lineTo(x, y) { line.push([x, y]); },
  })});
  await selection.select(event());
  assert.equal(element('sosWaveform').hidden, false);
  assert.equal(chart.hidden, true);
  assert.match(element('sosWaveformStatus').textContent, /Chưa có dạng sóng/);

  waveform = {samples: Array.from({length: 126}, (_, i) => 80000 + i), age_ms: 20,
    sample_rate_hz: 25, quality: 'noisy'};
  await element('reloadSosWaveform').emit('click');
  assert.equal(chart.hidden, false);
  assert.match(element('sosWaveformStatus').textContent, /ESP32.*có nhiễu/);
  assert.equal(line.length, 5 + 6 + 125);
  assert.ok(line.at(-1)[0] < 614);
  assert.ok(line.at(-1)[1] < line.at(-2)[1]);
  await selection.select(event({id: 13, event: 'remote'}));
  assert.equal(element('sosWaveform').hidden, true);
  assert.deepEqual(requested, [12, 12]);
});

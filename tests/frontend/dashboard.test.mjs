import test from 'node:test';
import assert from 'node:assert/strict';
import {mountDashboard} from '../../frontend/static/js/app.js';
import {createDashboardView} from '../../frontend/static/js/dashboard.js';
import {displayValue, coordinates, formatTime} from '../../frontend/static/js/format.js';
import {documentFixture, leafletFixture, statusFixture, timersFixture} from './helpers.mjs';

test('missing measurements display a dash while valid zero stays zero', () => {
  assert.equal(displayValue(null), '—');
  assert.equal(displayValue(undefined), '—');
  assert.equal(displayValue(0), 0);
  assert.equal(coordinates({lat: null, lon: 0}), null);
  assert.deepEqual(coordinates({lat: 0, lon: 0}), [0, 0]);
  const root = documentFixture();
  const view = createDashboardView(root);
  const data = statusFixture();
  data.latest.bpm = null;
  view.render(data);
  assert.equal(root.getElementById('bpm').textContent, '—');
  assert.equal(root.getElementById('battery').textContent, '0');
  assert.equal(root.getElementById('current').textContent, '0');
});

test('connection notices preserve no-data and 90-second stale thresholds', () => {
  const root = documentFixture(), view = createDashboardView(root);
  const data = statusFixture();
  data.latest.ts = 910;
  view.render(data);
  assert.equal(root.getElementById('connection').textContent, 'Đã nhận dữ liệu thiết bị');
  data.latest.ts = 909;
  view.render(data);
  assert.match(root.getElementById('connection').textContent, /ngoại tuyến/);
  view.render(statusFixture({latest: null}));
  assert.equal(root.getElementById('connection').textContent, 'Chưa có dữ liệu từ ESP32');
});

test('position satellites do not change ESP32 connectivity or stale measurements', () => {
  const root = documentFixture(), view = createDashboardView(root);
  const data = statusFixture({latest: null,
    last_location: {device_id: 'ngoc-01', lat: 21, lon: 105, ts: 1000, gps_satellites: 16}});
  view.render(data);
  assert.equal(root.getElementById('connection').textContent, 'Chưa có dữ liệu từ ESP32');
  assert.equal(root.getElementById('sat').textContent, '16');
  data.now += 301;
  view.render(data);
  assert.equal(root.getElementById('sat').textContent, '—');
});

test('PPG quality displays fresh, stale and missing results from the current packet', () => {
  const root = documentFixture(), view = createDashboardView(root);
  const label = root.getElementById('signalQuality');
  const data = statusFixture();
  data.latest.ts = data.now;
  data.latest.signal_quality = 'clean';
  view.render(data);
  assert.equal(label.textContent, 'Tín hiệu ổn định');
  data.latest.signal_quality = 'noisy';
  view.render(data);
  assert.match(label.textContent, /giữ yên tay và đo lại/);
  data.latest.ts = data.now - 91;
  view.render(data);
  assert.match(label.textContent, /^Dữ liệu cũ/);
  delete data.latest.signal_quality;
  view.render(data);
  assert.equal(label.textContent, 'Chưa có kết quả');
});

test('complete composition renders SOS and measurements even when map library is unavailable', async () => {
  const root = documentFixture(), timers = timersFixture();
  const api = {status: async () => statusFixture(), track: async () => ({points: []})};
  const controller = mountDashboard({root, api, leaflet: null, timers});
  await controller.refresh();
  assert.equal(root.getElementById('bpm').textContent, '72');
  assert.equal(root.getElementById('alerts').children[0].children[0].children[0].textContent, 'Nhấn nút SOS');
  assert.match(root.getElementById('map').textContent, /Bản đồ chưa tải được/);
  await root.getElementById('alerts').children[0].children[0].emit('click');
  assert.equal(root.getElementById('eventLocation').hidden, false);
  assert.match(root.getElementById('eventLocationMessage').textContent, /Chưa có tọa độ/);
  assert.equal(root.getElementById('bpm').textContent, '72');
  assert.equal([...timers.intervals.values()][0].milliseconds, 5000);
  controller.stop();
  assert.equal(timers.intervals.size, 0);
});

test('incoming events open the newest details and pulse once without reopening dismissed details', async () => {
  const root = documentFixture(), timers = timersFixture(), {leaflet, calls} = leafletFixture();
  const element = id => root.getElementById(id);
  const panel = element('eventLocation'), flash = element('newEventFlash'), scrolls = [];
  panel.scrollIntoView = options => scrolls.push(options);
  const data = statusFixture();
  const existing = data.alerts[0];
  const controller = mountDashboard({root, leaflet, timers, api: {
    status: async () => data, track: async () => ({points: []}),
  }});

  await controller.refresh();
  assert.equal(panel.hidden, false);
  assert.equal(flash.hidden, true);
  assert.equal(timers.timeouts.length, 0);
  assert.deepEqual(scrolls, []);

  const firstSos = {...existing, id: 2, lat: 21, lon: 105};
  const latest = {...existing, id: 3, event: 'high_bpm', bpm: 138, lat: 20, lon: 106};
  data.alerts = [latest, firstSos, existing];
  await controller.refresh();
  assert.equal(element('eventLocationTitle').textContent, 'Khẩn cấp · Nhịp tim cao · 138 BPM');
  assert.deepEqual(calls.circles, [[20, 106]]);
  assert.equal(scrolls.length, 1);
  assert.equal(flash.hidden, false);
  assert.match(element('newEventAnnouncement').textContent, /Sự kiện mới.*138 BPM/);
  assert.equal(timers.timeouts.length, 1);
  assert.equal(timers.timeouts[0].milliseconds, 6000);

  await element('closeEventLocation').emit('click');
  data.alerts = [{...latest, resolved_at: 1050}, firstSos, existing];
  await controller.refresh();
  assert.equal(panel.hidden, true);
  assert.equal(timers.timeouts.length, 1);

  data.alerts.unshift({...existing, id: 4});
  await controller.refresh();
  assert.equal(panel.hidden, false);
  assert.equal(element('eventLocationTitle').textContent, 'Nhấn nút SOS');
  assert.match(element('eventLocationMessage').textContent, /Chưa có tọa độ/);
  assert.equal(scrolls.length, 2);
  assert.equal(timers.timeouts[0].cleared, true);
  assert.equal(timers.timeouts.length, 2);
  timers.timeouts[1].handler();
  assert.equal(flash.hidden, true);
  assert.equal(element('newEventAnnouncement').textContent, '');
  controller.stop();
});

test('loading a history link takes priority over automatically opening existing events', async () => {
  const root = documentFixture(), timers = timersFixture();
  const linked = {...statusFixture().alerts[0], id: 42, event: 'low_bpm', bpm: 55};
  const controller = mountDashboard({root, leaflet: null, timers, search: '?event=42', api: {
    status: async () => statusFixture(), track: async () => ({points: []}),
    alert: async () => ({item: linked}),
  }});
  await controller.refresh();
  assert.equal(root.getElementById('eventLocationTitle').textContent, 'Cảnh báo nhịp tim thấp · 55 BPM');
  assert.equal(root.getElementById('newEventFlash').hidden, true);
  controller.stop();
});

test('resolving SOS clears the live route and the archived route opens on demand', async () => {
  const root = documentFixture(), timers = timersFixture(), {leaflet, calls} = leafletFixture();
  const element = id => root.getElementById(id);
  const original = {...statusFixture().alerts[0], ts: 1015, occurred_at: 1000, lat: 20.999, lon: 105};
  const points = [{id: 2, ts: 1010, lat: 21, lon: 105}, {id: 3, ts: 1020, lat: 21.001, lon: 105}];
  let item = original, archiveRequests = 0;
  const api = {
    status: async () => statusFixture({alerts: [item], last_location: points.at(-1)}),
    track: async (device, hours, scope) => {
      assert.equal(scope, 'sos');
      return {sos: {id: item.id, resolved_at: item.resolved_at}, points: item.resolved_at ? [] : points};
    },
    resolveAlert: async id => {
      assert.equal(id, original.id);
      item = {...original, resolved_at: 1030};
      return {item};
    },
    eventTrack: async id => {
      assert.equal(id, original.id);
      archiveRequests++;
      return {points: [points[0], original, points[1]]};
    },
  };
  const controller = mountDashboard({root, api, leaflet, timers});
  await controller.refresh();
  assert.equal(calls.lines.length, 1);
  assert.equal(calls.circleLayers.some(layer => layer.popup === 'Điểm kết thúc hành trình'), false);
  const [detail, actions] = element('alerts').children[0].children;
  await detail.emit('click');
  assert.equal(element('resolveAlert').hidden, false);
  await actions.children[1].emit('click');
  await controller.refresh();
  assert.equal(element('resolveAlert').hidden, true);
  assert.equal(element('showEventTrack').hidden, false);
  assert.match(element('alertResolutionStatus').textContent, /Đã xử lý lúc/);
  assert.equal(element('alerts').children[0].children[1].children[0].textContent, 'Đã xử lý');
  assert.equal(element('trackingStatus').textContent, 'Vụ SOS gần nhất đã xử lý');
  assert.equal(calls.lines.length, 1);
  assert.equal(calls.markers.length, 1);

  await element('showEventTrack').emit('click');
  assert.equal(calls.lines.length, 2);
  assert.deepEqual(calls.lines.at(-1), [[20.999, 105], [21, 105], [21.001, 105]]);
  assert.deepEqual(calls.bounds[0].positions, calls.lines.at(-1));
  const [start, end] = calls.circleLayers.slice(-2);
  const eventPin = calls.circleLayers.findLast(layer => layer.options.color === '#fbbf24');
  assert.deepEqual(start.position, eventPin.position);
  assert.deepEqual(end.position, [21.001, 105]);
  assert.equal(start.options.color, '#16a34a');
  assert.equal(end.options.color, '#dc2626');
  assert.equal(end.popup, 'Điểm kết thúc hành trình');
  assert.equal(element('trackHours').disabled, true);
  await controller.refresh();
  assert.equal(archiveRequests, 1);
  await element('closeEventLocation').emit('click');
  await controller.refresh();
  assert.equal(element('trackingStatus').textContent, 'Vụ SOS gần nhất đã xử lý');
  assert.equal(element('trackHours').disabled, false);
  controller.stop();
});

test('resolved BPM and SpO₂ alerts show their own route on demand', async () => {
  const root = documentFixture(), timers = timersFixture(), {leaflet, calls} = leafletFixture();
  const element = id => root.getElementById(id);
  const bpm = {...statusFixture().alerts[0], id: 2, event: 'high_bpm', bpm: 130, resolved_at: 1100};
  const spo2 = {...bpm, id: 3, event: 'low_spo2', spo2: 90, lat: null, lon: null};
  const remote = {...bpm, id: 4, event: 'remote'};
  const points = [{id: 5, ts: 1010, lat: 21, lon: 105}, {id: 6, ts: 1020, lat: 21.001, lon: 105}];
  const requests = [];
  const api = {
    status: async () => statusFixture({alerts: [bpm, spo2, remote]}),
    track: async () => ({points: []}),
    eventTrack: async id => { requests.push(id); return {points: id === bpm.id ? points : []}; },
  };
  const controller = mountDashboard({root, api, leaflet, timers});
  await controller.refresh();
  const select = index => element('alerts').children[index].children[0].emit('click');
  const trackButton = element('showEventTrack');

  await select(0);
  assert.equal(trackButton.hidden, false);
  await trackButton.emit('click');
  assert.deepEqual(calls.bounds.at(-1).positions, [[21, 105], [21.001, 105]]);

  await select(1);
  assert.equal(trackButton.hidden, false);
  await trackButton.emit('click');
  assert.match(element('trackingStatus').textContent, /chưa có điểm vị trí/);
  assert.deepEqual(requests, [bpm.id, spo2.id]);

  await select(2);
  assert.equal(trackButton.hidden, true);
  controller.stop();
});

test('urgent low heart rate uses the saved measurement and estimated event time', async () => {
  const root = documentFixture(), timers = timersFixture();
  const alert = {id: 2, event: 'low_bpm', severity: 'urgent', bpm: 39,
    device_id: 'ngoc-01', ts: 1000, occurred_at: 900, lat: null, lon: null};
  const api = {status: async () => statusFixture({alerts: [alert]}), track: async () => ({points: []})};
  const controller = mountDashboard({root, api, leaflet: null, timers});
  await controller.refresh();
  const button = root.getElementById('alerts').children[0].children[0];
  assert.match(button.className, /danger/);
  assert.equal(button.children[0].textContent, 'Khẩn cấp · Nhịp tim thấp · 39 BPM');
  assert.ok(button.children[1].textContent.startsWith(formatTime(900)));
  await button.emit('click');
  assert.match(root.getElementById('eventLocationTime').textContent, /phát sinh ước tính/);
  controller.stop();
});

test('overlapping polling shares one pending request', async () => {
  const root = documentFixture(), timers = timersFixture();
  let resolveStatus, requests = 0;
  const api = {status: () => { requests++; return new Promise(resolve => { resolveStatus = resolve; }); }, track: async () => ({points: []})};
  const controller = mountDashboard({root, api, leaflet: null, timers});
  const first = controller.refresh(), second = controller.refresh();
  assert.equal(first, second);
  assert.equal(requests, 1);
  resolveStatus(statusFixture());
  await first;
  controller.stop();
});

test('slow GPS history does not block fresh measurements or duplicate the same history request', async () => {
  const root = documentFixture(), timers = timersFixture();
  const data = statusFixture();
  let resolveHistory, historyRequests = 0;
  const api = {
    status: async () => data,
    track: () => { historyRequests++; return new Promise(resolve => { resolveHistory = resolve; }); },
  };
  const controller = mountDashboard({root, api, leaflet: null, timers});
  await controller.refresh();
  data.latest.bpm = 88;
  await controller.refresh();
  assert.equal(root.getElementById('bpm').textContent, '88');
  assert.equal(historyRequests, 1);
  resolveHistory({points: []});
  await Promise.resolve();
  assert.match(root.getElementById('trackingStatus').textContent, /0 điểm vị trí/);
  controller.stop();
});

test('locate button uses displayed device, stays disabled during request and refreshes command', async () => {
  const root = documentFixture(), timers = timersFixture();
  const data = statusFixture();
  data.latest.device_id = 'device-02';
  let resolveLocate, requestedDevice;
  const api = {
    status: async () => data,
    track: async () => ({points: []}),
    locate: device => { requestedDevice = device; return new Promise(resolve => { resolveLocate = resolve; }); },
  };
  const controller = mountDashboard({root, api, leaflet: null, timers});
  await controller.refresh();
  const action = root.getElementById('locate').emit('click');
  assert.equal(root.getElementById('locate').disabled, true);
  assert.equal(requestedDevice, 'device-02');
  data.commands = [{device_id: 'device-02', cmd: 'LOCATE'}];
  resolveLocate({ok: true, message: 'Đã xếp lệnh'});
  await action;
  assert.equal(root.getElementById('locate').disabled, false);
  assert.equal(root.getElementById('commandMessage').textContent, 'Đã xếp lệnh');
  assert.equal(root.getElementById('command').textContent, 'LOCATE');
  controller.stop();
});

test('failed commands show errors and restore the button', async () => {
  const root = documentFixture(), timers = timersFixture();
  const api = {status: async () => statusFixture(), track: async () => ({points: []}), locate: async () => { throw new Error('Mất kết nối'); }};
  const controller = mountDashboard({root, api, leaflet: null, timers});
  await controller.refresh();
  await root.getElementById('locate').emit('click');
  assert.equal(root.getElementById('commandMessage').textContent, 'Mất kết nối');
  assert.equal(root.getElementById('locate').disabled, false);
  controller.stop();
});

test('latest packet without GPS keeps the last valid location and only recenters once', async () => {
  const root = documentFixture(), timers = timersFixture(), {leaflet, calls} = leafletFixture();
  const data = statusFixture({last_location: {device_id: 'ngoc-01', lat: 21, lon: 105, ts: 1000}});
  const controller = mountDashboard({root, leaflet, timers, api: {status: async () => data, track: async () => ({points: []})}});
  await controller.refresh();
  data.latest = {...data.latest, lat: null, lon: null, ts: 1010};
  await controller.refresh();
  assert.equal(root.getElementById('position').textContent, 'Tọa độ: 21.000000, 105.000000');
  assert.equal(calls.markers.length, 1);
  assert.deepEqual(calls.views.map(view => view.zoom), [5, 16]);
  await root.getElementById('followGps').emit('click');
  assert.equal(calls.views.at(-1).zoom, 17);
  controller.stop();
});

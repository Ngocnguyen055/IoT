import {LoginRequiredError} from './api.js';
import {DEFAULT_DEVICE, LOCATION_FRESH_SECONDS, OFFLINE_AFTER_SECONDS, POLL_INTERVAL_MS} from './config.js';
import {displayValue, formatTime} from './format.js';

const signalQualityText = new Map([
  ['clean', 'Tín hiệu ổn định'],
  ['noisy', 'Tín hiệu chưa ổn định — giữ yên tay và đo lại'],
]);

export function createDashboardView(root, {timers = globalThis} = {}) {
  const element = id => root.getElementById(id);
  const flash = element('newEventFlash');
  const announcement = element('newEventAnnouncement');
  let flashTimer = null;

  function clearAlertFlash() {
    if (flashTimer !== null) timers.clearTimeout(flashTimer);
    flashTimer = null;
    if (flash) flash.hidden = true;
    if (announcement) announcement.textContent = '';
  }

  return {
    render(data) {
      const latest = data.latest;
      element('connection').textContent = !latest ? 'Chưa có dữ liệu từ ESP32'
        : data.now - latest.ts > OFFLINE_AFTER_SECONDS ? 'Thiết bị có thể đang ngoại tuyến — dữ liệu cuối đã cũ' : 'Đã nhận dữ liệu thiết bị';
      const quality = signalQualityText.get(latest?.signal_quality);
      const signalQuality = element('signalQuality');
      if (signalQuality) {
        signalQuality.textContent = quality
          ? (data.now - latest.ts > OFFLINE_AFTER_SECONDS ? 'Dữ liệu cũ · ' + quality : quality)
          : 'Chưa có kết quả';
      }
      if (latest) {
        const fields = {bpm: 'bpm', spo2: 'spo2', battery: 'battery_pct', voltage: 'battery_voltage', current: 'current_ma'};
        for (const [id, field] of Object.entries(fields)) element(id).textContent = displayValue(latest[field]);
        element('device').textContent = latest.device_id;
        element('time').textContent = formatTime(latest.ts);
      }
      const point = data.last_location;
      const satellites = point && 'gps_satellites' in point
        ? (data.now - point.ts <= LOCATION_FRESH_SECONDS ? point.gps_satellites : null)
        : (latest?.gps_satellites || null);
      element('sat').textContent = displayValue(satellites);
      const device = latest?.device_id || data.last_location?.device_id || DEFAULT_DEVICE;
      element('command').textContent = (data.commands.find(command => command.device_id === device) || {}).cmd || 'NONE';
      return device;
    },
    error: error => { element('connection').textContent = 'Lỗi tải dữ liệu: ' + error.message; },
    onLocate: handler => element('locate').addEventListener('click', handler),
    locateBusy: busy => { element('locate').disabled = busy; },
    commandMessage: message => { element('commandMessage').textContent = message; },
    flashAlert(label) {
      if (announcement) announcement.textContent = `Sự kiện mới · ${label}`;
      if (!flash) return;
      if (flashTimer !== null) timers.clearTimeout(flashTimer);
      flash.hidden = false;
      flashTimer = timers.setTimeout(clearAlertFlash, 6000);
    },
    clearAlertFlash,
  };
}

export function createDashboardController({api, view, alerts, location, tracking, onLatestEvent = () => {}, timers = globalThis}) {
  let device = DEFAULT_DEVICE, pendingRefresh = null, interval = null;
  let latestEventId = null;

  function refresh() {
    if (pendingRefresh) return pendingRefresh;
    pendingRefresh = (async () => {
      try {
        const data = await api.status();
        device = view.render(data);
        location.render(data.last_location, data.now, data.last_location?.device_id || data.latest?.device_id);
        alerts.render(data.alerts);
        const latestEvent = data.alerts[0];
        if (latestEventId === null) {
          latestEventId = latestEvent?.id ?? 0;
          if (latestEvent && latestEvent.resolved_at == null) onLatestEvent(latestEvent, false);
        } else if (latestEvent && latestEvent.id > latestEventId) {
          latestEventId = latestEvent.id;
          onLatestEvent(latestEvent, true);
        }
        void tracking.refresh(device);
      } catch (error) {
        if (!(error instanceof LoginRequiredError)) view.error(error);
      }
    })().finally(() => { pendingRefresh = null; });
    return pendingRefresh;
  }

  async function locate() {
    view.locateBusy(true);
    try {
      const data = await api.locate(device);
      view.commandMessage(data.message || data.error);
    } catch (error) {
      if (!(error instanceof LoginRequiredError)) view.commandMessage(error.message);
    } finally {
      view.locateBusy(false);
      await refresh();
    }
  }

  view.onLocate(locate);
  return {
    refresh,
    start() {
      if (interval !== null) return;
      void refresh();
      interval = timers.setInterval(refresh, POLL_INTERVAL_MS);
    },
    stop() {
      if (interval !== null) timers.clearInterval(interval);
      interval = null;
      view.clearAlertFlash();
    },
  };
}

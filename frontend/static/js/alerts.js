import {LoginRequiredError} from './api.js';
import {coordinates, formatTime} from './format.js';

const TITLES = {
  button: 'Nhấn nút SOS',
  low_bpm: 'Cảnh báo nhịp tim thấp',
  high_bpm: 'Cảnh báo BPM trên ngưỡng',
  low_spo2: 'Cảnh báo SpO₂ thấp',
  remote: 'Yêu cầu định vị từ website',
};

export const eventTitle = event => TITLES[event] || event;

const HEALTH_TYPES = new Map([
  ['low_bpm', {field: 'bpm', name: 'Nhịp tim thấp', urgent: value => value > 0 && value < 40}],
  ['high_bpm', {field: 'bpm', name: 'Nhịp tim cao', urgent: value => value > 120 && value < 260}],
  ['low_spo2', {field: 'spo2', name: 'SpO₂ thấp', urgent: value => value > 0 && value <= 92}],
]);

const SIGNAL_QUALITY_LABELS = new Map([
  ['clean', 'Tín hiệu ổn định'],
  ['noisy', 'Tín hiệu có nhiễu'],
]);

export const eventTime = item => item.occurred_at ?? item.ts;
export const supportsEventTrack = item => item.event === 'button' || HEALTH_TYPES.has(item.event);

export function eventSignalQuality(item) {
  if (!HEALTH_TYPES.has(item.event)) return null;
  return SIGNAL_QUALITY_LABELS.get(item.signal_quality) ?? 'Chưa có kết quả';
}

function isUrgent(item, type) {
  if (item.severity != null) return item.severity === 'urgent';
  // Older firmware sent only the event type and measurement.
  const value = item[type.field];
  return Number.isFinite(value) && type.urgent(value);
}

export function eventStyle(item) {
  if (item.event === 'button') return ' danger';
  const type = HEALTH_TYPES.get(item.event);
  if (!type) return '';
  return isUrgent(item, type) ? ' danger' : ' warning';
}

export function eventLabel(item) {
  const type = HEALTH_TYPES.get(item.event);
  if (!type) return eventTitle(item.event);
  const title = isUrgent(item, type) ? `Khẩn cấp · ${type.name}` : eventTitle(item.event);
  const value = item[type.field];
  if (!Number.isFinite(value)) return title;
  return `${title} · ${value}${type.field === 'bpm' ? ' BPM' : '%'}`;
}

export function createAlertActions(root, resolveAlert, {showUnresolved = false} = {}) {
  const pending = new Map();
  const confirmed = new Map();

  return item => {
    const controls = root.createElement('div');
    const badge = root.createElement('span');
    const button = root.createElement('button');
    const error = root.createElement('span');
    controls.className = 'alert-actions';
    badge.role = 'status';
    button.className = 'outline alert-action-button';
    button.type = 'button';
    button.ariaLabel = `Xử lý ${eventLabel(item)} lúc ${formatTime(eventTime(item))}`;
    error.className = 'alert-action-error';
    error.role = 'alert';
    error.hidden = true;
    controls.append(badge, button, error);

    function renderState(resolvedAt) {
      const resolved = resolvedAt != null;
      badge.hidden = !resolved && !showUnresolved;
      badge.className = resolved ? 'alert-status resolved' : 'alert-status';
      badge.textContent = resolved ? 'Đã xử lý' : 'Chưa xử lý';
      badge.title = resolved ? `Đã xử lý lúc ${formatTime(resolvedAt)}` : '';
      button.hidden = resolved || !resolveAlert;
      button.disabled = false;
      button.textContent = 'Xử lý';
    }

    async function showPending(operation) {
      button.disabled = true;
      button.textContent = 'Đang lưu…';
      error.hidden = true;
      try {
        renderState((await operation).resolved_at);
      } catch (failure) {
        renderState(item.resolved_at ?? confirmed.get(item.id));
        if (!(failure instanceof LoginRequiredError)) {
          error.textContent = failure.message || 'Không thể lưu trạng thái.';
          error.hidden = false;
        }
      }
    }

    if (item.resolved_at != null) confirmed.delete(item.id);
    renderState(item.resolved_at ?? confirmed.get(item.id));
    const saving = pending.get(item.id);
    if (!button.hidden && saving) void showPending(saving);
    button.addEventListener('click', () => {
      if (button.hidden || button.disabled) return;
      const operation = Promise.resolve().then(() => resolveAlert(item.id)).then(updated => {
        confirmed.set(item.id, updated.resolved_at);
        return updated;
      }).finally(() => pending.delete(item.id));
      pending.set(item.id, operation);
      return showPending(operation);
    });
    return controls;
  };
}

export function createAlertsView(root, {onSelect = () => {}, resolveAlert} = {}) {
  const container = root.getElementById('alerts');
  const renderActions = createAlertActions(root, resolveAlert);
  let lastRender;
  return {
    render(alerts) {
      const signature = JSON.stringify(alerts);
      if (signature === lastRender) return;
      lastRender = signature;
      container.replaceChildren();
      if (!alerts.length) {
        container.textContent = 'Chưa có cảnh báo hoặc sự kiện.';
        return;
      }
      for (const alert of alerts) {
        const row = root.createElement('div');
        row.className = 'event event-row';
        const box = root.createElement('button');
        box.type = 'button';
        box.className = 'event-button' + eventStyle(alert);
        const title = root.createElement('b');
        title.textContent = eventLabel(alert);
        const details = root.createElement('small');
        details.textContent = formatTime(eventTime(alert));
        const locationTag = root.createElement('span');
        const hasCoordinates = coordinates(alert) !== null;
        locationTag.className = hasCoordinates ? 'location-tag current' : 'location-tag none';
        locationTag.textContent = hasCoordinates ? 'Có tọa độ' : 'Chưa có tọa độ';
        details.append(locationTag);
        box.addEventListener('click', () => onSelect(alert));
        box.append(title, details);
        row.append(box, renderActions(alert));
        container.append(row);
      }
    },
  };
}

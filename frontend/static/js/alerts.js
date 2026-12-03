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

export const eventTime = item => item.occurred_at ?? item.ts;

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

export function createAlertsView(root, {onSelect = () => {}} = {}) {
  const container = root.getElementById('alerts');
  return {
    render(alerts) {
      container.replaceChildren();
      if (!alerts.length) {
        container.textContent = 'Chưa có cảnh báo hoặc sự kiện.';
        return;
      }
      for (const alert of alerts) {
        const box = root.createElement('button');
        box.type = 'button';
        box.className = 'event event-button' + eventStyle(alert);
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
        container.append(box);
      }
    },
  };
}

import {LoginRequiredError} from './api.js';
import {eventTime} from './alerts.js';
import {DEFAULT_DEVICE} from './config.js';
import {coordinates, formatTime} from './format.js';

function withEventStart(item, points) {
  const position = coordinates(item);
  if (!position) return points;
  const [lat, lon] = position;
  const start = {id: item.id, ts: eventTime(item), lat, lon};
  return [start, ...points.filter(point => point.id !== item.id
    && !(point.ts === start.ts && point.lat === lat && point.lon === lon))];
}

export function createTracking(root, api, map) {
  const element = id => root.getElementById(id);
  const hoursControl = element('trackHours');
  const visibility = element('showTrack');
  const status = element('trackingStatus');
  let device = DEFAULT_DEVICE, signature = '', requestVersion = 0;
  let pending = null, pendingSelection = null;
  let archivedEvent = null, trackedSos = null, liveVisibility = true;

  function refresh(nextDevice = device, force = false) {
    device = nextDevice;
    const archive = archivedEvent;
    if (archive !== null && !force) return pending;
    const hours = Number(hoursControl.value);
    const shown = visibility.checked;
    const selection = `${device}:${hours}:${shown}:${archive?.id ?? ''}`;
    if (!force && pending && pendingSelection === selection) return pending;
    const version = ++requestVersion;
    pendingSelection = selection;
    pending = (async () => {
      try {
        const data = archive === null ? await api.track(device, hours, 'sos') : await api.eventTrack(archive.id);
        if (version !== requestVersion) return;
        if (archive === null) trackedSos = data.sos?.id ?? null;
        const recordedPoints = data.points || [];
        const points = archive === null ? recordedPoints : withEventStart(archive, recordedPoints);
        const first = points[0], last = points[points.length - 1];
        const nextSignature = `${selection}:${data.sos?.id ?? ''}:${points.length}:${first?.id}:${last?.id}`;
        if (force || nextSignature !== signature) {
          signature = nextSignature;
          map.renderTrack(points, shown, archive !== null);
        }
        const limit = recordedPoints.length >= 1000 ? ' · Đã giới hạn 1000 điểm theo dõi' : '';
        if (archive !== null) {
          status.textContent = points.length
            ? `Hành trình sự kiện · ${points.length} điểm vị trí${limit}`
            : 'Sự kiện này chưa có điểm vị trí để vẽ hành trình';
        } else if (data.sos?.resolved_at != null) {
          status.textContent = 'Vụ SOS gần nhất đã xử lý';
        } else {
          const prefix = data.sos ? 'Theo dõi SOS · ' : '';
          status.textContent = `${prefix}${points.length} điểm vị trí (${hours} giờ) · Điểm cuối: ${last ? formatTime(last.ts) : '—'}${limit}`;
        }
      } catch (error) {
        if (version === requestVersion && !(error instanceof LoginRequiredError)) {
          status.textContent = 'Lỗi tải hành trình: ' + error.message;
        }
      }
    })().finally(() => {
      if (version === requestVersion) {
        pending = null;
        pendingSelection = null;
      }
    });
    return pending;
  }

  function selectArchive(item) {
    archivedEvent = item;
    hoursControl.disabled = item !== null;
    map.renderTrack([], false);
    status.textContent = 'Đang tải hành trình…';
    return refresh(device, true);
  }

  hoursControl.addEventListener('change', () => refresh(device, true));
  visibility.addEventListener('change', () => refresh(device, true));
  element('followGps').addEventListener('click', () => {
    if (!map.follow()) status.textContent = 'Chưa có tọa độ để định tâm bản đồ';
  });
  return {
    refresh,
    refreshAfterResolution(item) {
      if (archivedEvent !== null) return;
      if (trackedSos === item.id) {
        map.renderTrack([], false);
        status.textContent = 'Vụ SOS gần nhất đã xử lý';
      }
      return refresh(device, true);
    },
    showArchive(item) {
      if (archivedEvent === null) liveVisibility = visibility.checked;
      visibility.checked = true;
      return selectArchive(item);
    },
    clearArchive() {
      if (archivedEvent !== null) {
        visibility.checked = liveVisibility;
        return selectArchive(null);
      }
    },
  };
}

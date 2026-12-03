import {LoginRequiredError} from './api.js';
import {DEFAULT_DEVICE} from './config.js';
import {formatTime} from './format.js';

export function createTracking(root, api, map) {
  const element = id => root.getElementById(id);
  const hoursControl = element('trackHours');
  const visibility = element('showTrack');
  const status = element('trackingStatus');
  let device = DEFAULT_DEVICE, signature = '', requestVersion = 0;
  let pending = null, pendingSelection = null;
  let archivedSos = null, trackedSos = null, liveVisibility = true;

  function refresh(nextDevice = device, force = false) {
    device = nextDevice;
    const archive = archivedSos;
    if (archive !== null && !force) return pending;
    const hours = Number(hoursControl.value);
    const shown = visibility.checked;
    const selection = `${device}:${hours}:${shown}:${archive ?? ''}`;
    if (!force && pending && pendingSelection === selection) return pending;
    const version = ++requestVersion;
    pendingSelection = selection;
    pending = (async () => {
      try {
        const data = archive === null ? await api.track(device, hours, 'sos') : await api.sosTrack(archive);
        if (version !== requestVersion) return;
        if (archive === null) trackedSos = data.sos?.id ?? null;
        const points = data.points || [];
        const first = points[0], last = points[points.length - 1];
        const nextSignature = `${selection}:${data.sos?.id ?? ''}:${points.length}:${first?.id}:${last?.id}`;
        if (force || nextSignature !== signature) {
          signature = nextSignature;
          map.renderTrack(points, shown, archive !== null);
        }
        const limit = points.length >= 1000 ? ' · Đã giới hạn 1000 điểm' : '';
        if (archive !== null) {
          status.textContent = `Hành trình SOS đã xử lý · ${points.length} điểm vị trí${limit}`;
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

  function selectArchive(identifier) {
    archivedSos = identifier;
    hoursControl.disabled = identifier !== null;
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
      if (archivedSos !== null) return;
      if (trackedSos === item.id) {
        map.renderTrack([], false);
        status.textContent = 'Vụ SOS gần nhất đã xử lý';
      }
      return refresh(device, true);
    },
    showArchive(identifier) {
      if (archivedSos === null) liveVisibility = visibility.checked;
      visibility.checked = true;
      return selectArchive(identifier);
    },
    clearArchive() {
      if (archivedSos !== null) {
        visibility.checked = liveVisibility;
        return selectArchive(null);
      }
    },
  };
}

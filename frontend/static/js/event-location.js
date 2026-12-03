import {LoginRequiredError} from './api.js';
import {eventLabel, eventSignalQuality, eventStyle, eventTime} from './alerts.js';
import {coordinates, formatTime} from './format.js';

function drawWaveform(canvas, {samples, age_ms, sample_rate_hz}) {
  const ctx = canvas.getContext('2d');
  if (!ctx) return false;
  const {width, height} = canvas;
  const left = 65, right = width - 26, top = 30, bottom = height - 44;
  const max = Math.max(...samples), min = Math.min(...samples);
  const padding = Math.max(1, Math.ceil((max - min) * 0.05));
  const low = min - padding, high = max + padding;
  const age = age_ms / 1000, span = (samples.length - 1) / sample_rate_hz + age;
  const x = secondsBefore => right - (right - left) * secondsBefore / span;
  const y = value => bottom - (bottom - top) * (value - low) / (high - low);
  ctx.clearRect(0, 0, width, height);
  ctx.lineWidth = 1;
  ctx.strokeStyle = '#374964';
  ctx.fillStyle = '#c7d9ed';
  ctx.font = '13px system-ui, sans-serif';
  ctx.textAlign = 'left';
  ctx.fillText('Biên độ IR (ADC)', left, 18);
  ctx.textAlign = 'right';
  for (let i = 0; i <= 4; i++) {
    const value = low + i * (high - low) / 4;
    const py = y(value);
    ctx.fillText(Math.round(value).toLocaleString('vi-VN'), left - 8, py + 4);
    ctx.beginPath();
    ctx.moveTo(left, py);
    ctx.lineTo(right, py);
    ctx.stroke();
  }
  ctx.textAlign = 'center';
  for (let second = 5; second >= 0; second--) {
    const px = x(second);
    ctx.fillText(second ? `−${second}` : '0', px, bottom + 18);
    ctx.beginPath();
    ctx.moveTo(px, top);
    ctx.lineTo(px, bottom);
    ctx.stroke();
  }
  ctx.fillText('Thời gian so với lúc nhấn SOS (giây)', (left + right) / 2, height - 7);
  ctx.strokeStyle = '#67d8f7';
  ctx.lineWidth = 2;
  ctx.beginPath();
  samples.forEach((value, index) => {
    const px = x((samples.length - 1 - index) / sample_rate_hz + age);
    if (index === 0) ctx.moveTo(px, y(value));
    else ctx.lineTo(px, y(value));
  });
  ctx.stroke();
  return true;
}

export function createEventLocation({root, api, map, search = '', tracking, resolveAlert}) {
  const element = id => root.getElementById(id);
  const panel = element('eventLocation');
  if (!panel) return {select() {}, updateResolution() {}, async openLinked() {}};
  const title = element('eventLocationTitle');
  const time = element('eventLocationTime');
  const signalQuality = element('eventSignalQuality');
  const signalQualityText = element('eventSignalQualityText');
  const resolveButton = element('resolveAlert');
  const archiveButton = element('showSosTrack');
  const resolutionStatus = element('alertResolutionStatus');
  const message = element('eventLocationMessage');
  const googleMaps = element('eventGoogleMaps');
  const waveform = element('sosWaveform');
  const waveformStatus = element('sosWaveformStatus');
  const waveformChart = element('sosWaveformChart');
  const reloadWaveform = element('reloadSosWaveform');
  let requestVersion = 0;
  let sosIdentifier = null;
  let selectedItem = null;

  function renderResolution(item) {
    if (!resolveButton || !archiveButton || !resolutionStatus) return;
    const resolved = item?.resolved_at != null;
    resolveButton.hidden = !item || resolved || !resolveAlert;
    resolveButton.disabled = false;
    archiveButton.hidden = item?.event !== 'button' || !resolved || !tracking || !api.sosTrack;
    resolutionStatus.hidden = !resolved;
    resolutionStatus.textContent = resolved ? `Đã xử lý lúc ${formatTime(item.resolved_at)}` : '';
  }

  async function resolveSelected() {
    if (resolveButton.hidden || resolveButton.disabled || !selectedItem) return;
    const version = requestVersion;
    resolveButton.disabled = true;
    resolutionStatus.hidden = false;
    resolutionStatus.textContent = 'Đang lưu trạng thái sự kiện…';
    try {
      await resolveAlert(selectedItem.id);
    } catch (failure) {
      if (version === requestVersion && !(failure instanceof LoginRequiredError)) {
        resolutionStatus.textContent = failure.message || 'Không thể lưu trạng thái sự kiện.';
      }
    } finally {
      if (version === requestVersion) resolveButton.disabled = false;
    }
  }

  async function loadWaveform(identifier) {
    const version = requestVersion;
    reloadWaveform.disabled = true;
    waveformChart.hidden = true;
    waveformStatus.textContent = 'Đang đọc dạng sóng…';
    try {
      const {waveform: item} = await api.sosWaveform(identifier);
      if (version !== requestVersion) return;
      if (!item) {
        waveformStatus.textContent = 'Chưa có dạng sóng cho sự kiện này. Cần khoảng 5 giây tiếp xúc liên tục trước khi bấm SOS.';
      } else if (drawWaveform(waveformChart, item)) {
        waveformChart.hidden = false;
        waveformStatus.textContent = item.quality === 'noisy'
          ? 'PPGNet trên ESP32 đánh giá tín hiệu gần thời điểm bấm nút có nhiễu.'
          : '';
      } else {
        waveformStatus.textContent = 'Trình duyệt không thể vẽ dạng sóng.';
      }
    } catch (failure) {
      if (version === requestVersion && !(failure instanceof LoginRequiredError)) {
        waveformStatus.textContent = 'Không thể đọc dạng sóng. Bạn có thể thử tải lại.';
      }
    } finally {
      if (version === requestVersion) reloadWaveform.disabled = false;
    }
  }

  function reveal(scroll = true) {
    panel.hidden = false;
    if (scroll) {
      const reducedMotion = globalThis.matchMedia?.('(prefers-reduced-motion: reduce)').matches;
      panel.scrollIntoView?.({behavior: reducedMotion ? 'auto' : 'smooth', block: 'start'});
    }
  }

  function render(item, scroll = true) {
    selectedItem = item;
    renderResolution(item);
    panel.className = 'event-location' + eventStyle(item);
    title.textContent = eventLabel(item);
    const occurredAt = eventTime(item);
    const timestamp = formatTime(occurredAt);
    const estimate = item.occurred_at == null ? '' : 'Thời điểm phát sinh ước tính · ';
    time.textContent = `${estimate}${timestamp} · Thiết bị: ${item.device_id}`;
    if (signalQuality && signalQualityText) {
      const quality = eventSignalQuality(item);
      signalQuality.hidden = quality === null;
      signalQualityText.textContent = quality ?? '';
    }
    const position = coordinates(item);
    googleMaps.hidden = !position;
    if (!position) {
      map.clearEvent();
      message.textContent = 'Chưa có tọa độ được lưu cùng sự kiện này.';
    } else {
      const text = position.map(value => value.toFixed(6)).join(', ');
      const popup = root.createElement('div');
      popup.className = 'event-map-popup';
      const heading = root.createElement('b');
      const details = root.createElement('div');
      const separator = root.createElement('span');
      const deviceName = root.createElement('span');
      const coordinateLine = root.createElement('div');
      heading.textContent = eventLabel(item);
      const date = new Date(occurredAt * 1000);
      details.textContent = `${date.toLocaleTimeString('vi-VN')}, ${date.toLocaleDateString('vi-VN')}`;
      separator.className = 'event-map-popup-separator';
      separator.textContent = ' • ';
      deviceName.textContent = item.device_id;
      details.append(separator, deviceName);
      coordinateLine.textContent = text;
      popup.append(heading, details, coordinateLine);
      const shown = map.showEvent(item, popup);
      const capturedAt = item.location_ts == null ? '' : ` · Ghi nhận lúc ${formatTime(item.location_ts)}`;
      message.textContent = `Tọa độ: ${text}${capturedAt}. ` + (shown
        ? 'Điểm màu cam đánh dấu vị trí đã lưu cùng sự kiện.'
        : 'Bản đồ chưa tải được. Bạn có thể mở vị trí này trên Google Maps.');
      googleMaps.href = `https://www.google.com/maps/search/?api=1&query=${encodeURIComponent(text)}`;
    }
    reveal(scroll);
    if (waveform) {
      sosIdentifier = item.event === 'button' ? item.id : null;
      waveform.hidden = sosIdentifier === null || !api.sosWaveform;
      if (!waveform.hidden) return loadWaveform(sosIdentifier);
    }
  }

  function error(text) {
    selectedItem = null;
    renderResolution(null);
    map.clearEvent();
    panel.className = 'event-location';
    title.textContent = 'Vị trí sự kiện';
    time.textContent = '';
    if (signalQuality) signalQuality.hidden = true;
    googleMaps.hidden = true;
    if (waveform) waveform.hidden = true;
    message.textContent = text;
    reveal();
  }

  element('closeEventLocation').addEventListener('click', () => {
    requestVersion++;
    selectedItem = null;
    tracking?.clearArchive();
    map.clearEvent();
    panel.hidden = true;
  });
  resolveButton?.addEventListener('click', resolveSelected);
  archiveButton?.addEventListener('click', () => {
    if (selectedItem?.event === 'button' && selectedItem.resolved_at != null) {
      return tracking?.showArchive(selectedItem.id);
    }
  });
  reloadWaveform?.addEventListener('click', () => loadWaveform(sosIdentifier));

  return {
    updateResolution(item) {
      if (selectedItem?.id === item.id) {
        selectedItem = item;
        renderResolution(item);
      }
    },
    select(item, {scroll = true} = {}) {
      requestVersion++;
      tracking?.clearArchive();
      return render(item, scroll);
    },
    async openLinked() {
      const identifier = new URLSearchParams(search).get('event');
      if (identifier === null) return;
      const version = ++requestVersion;
      tracking?.clearArchive();
      selectedItem = null;
      renderResolution(null);
      if (!/^[1-9][0-9]{0,18}$/.test(identifier)) {
        error('Liên kết sự kiện không hợp lệ.');
        return;
      }
      panel.className = 'event-location';
      title.textContent = 'Vị trí sự kiện';
      time.textContent = '';
      if (signalQuality) signalQuality.hidden = true;
      googleMaps.hidden = true;
      if (waveform) waveform.hidden = true;
      message.textContent = 'Đang đọc sự kiện…';
      reveal();
      try {
        const response = await api.alert(identifier);
        if (version === requestVersion) await render(response.item);
      } catch (failure) {
        if (version === requestVersion && !(failure instanceof LoginRequiredError)) {
          error(failure.message || 'Không thể đọc sự kiện. Bạn thử tải lại trang nhé.');
        }
      }
    },
  };
}

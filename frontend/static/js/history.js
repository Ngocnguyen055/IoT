import {createApi, LoginRequiredError} from './api.js';
import {createAlertActions, eventLabel, eventStyle, eventTime} from './alerts.js';
import {coordinates, formatTime} from './format.js';

const measurement = (value, unit) => value === null || value === undefined ? '—' : `${value} ${unit}`;

export function createHistoryView(root, {resolveAlert} = {}) {
  const element = id => root.getElementById(id);
  const notice = element('historyNotice');
  const rows = element('historyRows');
  const table = element('historyTable');
  const resolveAll = element('historyResolveAll');
  const dialog = element('historyResolveDialog');
  const renderActions = createAlertActions(root, resolveAlert, {showUnresolved: true});
  const cell = text => {
    const result = root.createElement('td');
    result.textContent = text;
    return result;
  };
  function setResolveAllEnabled(enabled) {
    if (resolveAll) resolveAll.disabled = !enabled;
  }

  return {
    onPrevious: handler => element('historyPrevious').addEventListener('click', handler),
    onNext: handler => element('historyNext').addEventListener('click', handler),
    onRefresh: handler => element('historyRefresh').addEventListener('click', handler),
    onResolveAll(handler) {
      if (!resolveAll || !dialog) return;
      resolveAll.addEventListener('click', () => {
        if (resolveAll.disabled || dialog.open) return;
        dialog.returnValue = '';
        dialog.showModal();
      });
      dialog.addEventListener('close', () => {
        if (dialog.returnValue === 'resolve') return handler();
      });
    },
    busy(value, pagination) {
      element('historyPrevious').disabled = value || !pagination?.has_previous;
      element('historyNext').disabled = value || !pagination?.has_next;
      element('historyRefresh').disabled = value;
      setResolveAllEnabled(!value && pagination?.has_unresolved);
      rows.ariaBusy = String(value);
    },
    setResolveAllEnabled,
    loading(message = 'Đang tải lịch sử…') {
      notice.className = 'notice';
      notice.textContent = message;
    },
    render(items, page, {keepScroll = false, message} = {}) {
      const scrollTop = table.scrollTop;
      rows.replaceChildren();
      if (!items.length) {
        const row = root.createElement('tr'), message = cell('Chưa có cảnh báo hoặc sự kiện.');
        message.colSpan = 8;
        message.className = 'history-empty';
        row.append(message);
        rows.append(row);
      }
      for (const item of items) {
        const row = root.createElement('tr');
        const event = root.createElement('td'), badge = root.createElement('a');
        badge.className = 'event-badge event-location-link' + eventStyle(item);
        badge.href = `/?event=${encodeURIComponent(item.id)}#eventLocation`;
        badge.title = 'Xem chi tiết sự kiện';
        badge.textContent = eventLabel(item);
        event.append(badge);
        const position = coordinates(item);
        const location = cell('Chưa có tọa độ');
        if (position) {
          const link = root.createElement('a');
          link.className = 'text-link';
          link.href = badge.href;
          link.textContent = position.map(value => value.toFixed(5)).join(', ');
          location.replaceChildren(link);
        }
        const time = cell(formatTime(eventTime(item)));
        if (item.occurred_at != null) time.title = 'Thời điểm phát sinh ước tính';
        const status = root.createElement('td');
        status.append(renderActions(item));
        row.append(time, event, cell(item.device_id), cell(measurement(item.bpm, 'BPM')),
          cell(measurement(item.spo2, '%')), cell(measurement(item.battery_pct, '%')),
          location, status);
        rows.append(row);
      }
      element('historyPage').textContent = `Trang ${page}`;
      element('historyCount').textContent = `${items.length} sự kiện`;
      table.scrollTop = keepScroll ? scrollTop : 0;
      notice.className = 'notice';
      notice.textContent = message ?? (items.length ? 'Chọn “Về mới nhất” để cập nhật các sự kiện vừa đến.' : 'Chưa có lịch sử cảnh báo.');
    },
    error(error) {
      notice.className = 'notice error';
      notice.textContent = error.message || 'Không thể tải lịch sử. Vui lòng thử lại.';
    },
  };
}

export function createHistoryController({api, view}) {
  let pagination = null, page = 1, pending = null;
  let currentParameters = {};

  function run(operation) {
    if (pending) return pending;
    view.busy(true, pagination);
    pending = (async () => {
      try {
        await operation();
      } catch (error) {
        if (!(error instanceof LoginRequiredError)) view.error(error);
      } finally {
        view.busy(false, pagination);
      }
    })().finally(() => { pending = null; });
    return pending;
  }

  async function loadPage(parameters, targetPage, options) {
    const response = await api.alerts(parameters);
    if (pagination?.snapshot === response.pagination.snapshot && pagination.has_unresolved === false) {
      response.pagination.has_unresolved = false;
    }
    pagination = response.pagination;
    currentParameters = {...parameters, snapshot: pagination.snapshot};
    page = targetPage;
    view.render(response.items, page, options);
  }

  function load(parameters = {}, targetPage = 1) {
    return run(async () => {
      view.loading();
      await loadPage(parameters, targetPage);
    });
  }

  function resolveAll() {
    if (!pagination?.has_unresolved) return;
    return run(async () => {
      view.loading('Đang xử lý các sự kiện…');
      const {resolved} = await api.resolveAllAlerts(pagination.snapshot);
      pagination.has_unresolved = false;
      const message = resolved ? `Đã xử lý ${resolved} sự kiện.` : 'Các sự kiện trong lịch sử đã tải đều đã được xử lý.';
      try {
        await loadPage(currentParameters, page, {keepScroll: true, message});
      } catch (error) {
        if (error instanceof LoginRequiredError) throw error;
        throw new Error(`${message} Chưa tải lại được danh sách. Bạn có thể bấm “Về mới nhất”.`);
      }
    });
  }

  async function resolveAlert(id) {
    const snapshot = pagination.snapshot;
    const {item, has_unresolved: hasUnresolved} = await api.resolveAlert(id, snapshot);
    if (hasUnresolved === false && pagination.snapshot === snapshot) {
      pagination.has_unresolved = false;
      view.setResolveAllEnabled(false);
    }
    return item;
  }

  view.onNext(() => pagination?.has_next ? load({snapshot: pagination.snapshot, before: pagination.next_before}, page + 1) : undefined);
  view.onPrevious(() => pagination?.has_previous ? load({snapshot: pagination.snapshot, after: pagination.previous_after}, Math.max(1, page - 1)) : undefined);
  view.onRefresh(() => load({}, 1));
  if (api.resolveAllAlerts) view.onResolveAll(resolveAll);
  return {refresh: () => load({}, 1), resolveAlert};
}

export function mountHistory({root = globalThis.document, api = createApi()} = {}) {
  const view = createHistoryView(root, {resolveAlert: api.resolveAlert ? id => controller.resolveAlert(id) : undefined});
  const controller = createHistoryController({api, view});
  return controller;
}

if (typeof document !== 'undefined' && document.getElementById('historyRows')) {
  void mountHistory().refresh();
}

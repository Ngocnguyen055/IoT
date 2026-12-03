import {createApi} from './api.js';
import {createAlertsView, eventLabel} from './alerts.js';
import {createDashboardController, createDashboardView} from './dashboard.js';
import {createLocationView} from './location.js';
import {createMapView} from './map.js';
import {createTracking} from './tracking.js';
import {createEventLocation} from './event-location.js';

export function mountDashboard({root = globalThis.document, api = createApi(), leaflet = globalThis.L, clipboard = globalThis.navigator?.clipboard, timers = globalThis, search = globalThis.location?.search || ''} = {}) {
  const map = createMapView(root, leaflet);
  const tracking = createTracking(root, api, map);
  const view = createDashboardView(root, {timers});
  const hasLinkedEvent = new URLSearchParams(search).has('event');
  const resolveAlert = api.resolveAlert ? async id => {
    const {item} = await api.resolveAlert(id);
    eventLocation.updateResolution(item);
    if (item.event === 'button') void tracking.refreshAfterResolution(item);
    void controller.refresh();
    return item;
  } : undefined;
  const eventLocation = createEventLocation({root, api, map, search, tracking, resolveAlert});
  const controller = createDashboardController({
    api,
    view,
    alerts: createAlertsView(root, {onSelect: item => eventLocation.select(item), resolveAlert}),
    location: createLocationView(root, map, {clipboard, timers}),
    tracking,
    onLatestEvent(item, isNew) {
      if (isNew) view.flashAlert(eventLabel(item));
      if (isNew || !hasLinkedEvent) void eventLocation.select(item, {scroll: isNew});
    },
    timers,
  });
  controller.start();
  void eventLocation.openLinked();
  return controller;
}

if (typeof document !== 'undefined') mountDashboard();

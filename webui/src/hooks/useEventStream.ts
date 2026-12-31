import { createSharedComposable } from '@vueuse/core';
import type { QbTorrentInfo } from '#/downloader';
import type { UpdateProgress } from '#/update';

export interface StatusPayload {
  status: boolean;
  version: string;
  first_run: boolean;
}

export interface NotificationStreamPayload {
  unread_count: number;
  latest_id: number;
  revision: number;
}

/** SSE `bus` frame: events published by the host and plugins on the event bus */
export interface BusEvent {
  kind: string;
  payload: unknown;
}

const RECONNECT_BASE_DELAY_MS = 1000;
const RECONNECT_MAX_DELAY_MS = 15000;
/** Close the stream after the tab stays hidden this long; reconnect when visible (the server resends a snapshot) */
const HIDDEN_CLOSE_DELAY_MS = 30000;
/** Cap on accumulated log text, matching the tail read budget of the backend /log */
const LOG_MAX_CHARS = 512 * 1024;

/**
 * A single SSE connection (api/v1/events/stream) pushing status/downloader/log updates,
 * replacing the separate polling loops of useAppInfo / downloader.vue / log store.
 *
 * `connected` is for the three consumers: when true they skip their own polling requests and use
 * `statusData`/`downloaderData`/`logData`; when the connection drops or EventSource is
 * unsupported, `connected` stays false and consumers fall back to their original polling.
 */
export const useEventStream = createSharedComposable(() => {
  const { isLoggedIn } = useAuth();

  const connected = ref(false);
  const statusData = ref<StatusPayload | null>(null);
  const downloaderData = ref<QbTorrentInfo[] | null>(null);
  const logData = ref<string | null>(null);
  const updateData = ref<UpdateProgress | null>(null);
  const notificationData = ref<NotificationStreamPayload | null>(null);

  const busListeners = new Map<string, Set<(payload: unknown) => void>>();

  /** Subscribe to bus event `kind`; events published while disconnected are not replayed. Returns an unsubscribe function */
  function onBus(kind: string, callback: (payload: unknown) => void) {
    const listeners = busListeners.get(kind) ?? new Set();
    listeners.add(callback);
    busListeners.set(kind, listeners);
    return () => {
      listeners.delete(callback);
    };
  }

  let source: EventSource | null = null;
  let retryCount = 0;
  let retryTimer: ReturnType<typeof setTimeout> | undefined;
  let hiddenTimer: ReturnType<typeof setTimeout> | undefined;
  /** Closed on purpose because the tab was hidden for long; no reconnect until the page is visible */
  let suspended = false;

  function teardown() {
    source?.close();
    source = null;
    connected.value = false;
  }

  function scheduleReconnect() {
    clearTimeout(retryTimer);
    const delay = Math.min(
      RECONNECT_BASE_DELAY_MS * 2 ** retryCount,
      RECONNECT_MAX_DELAY_MS
    );
    retryCount += 1;
    retryTimer = setTimeout(() => {
      if (isLoggedIn.value && !suspended) connect();
    }, delay);
  }

  function connect() {
    if (!isLoggedIn.value || typeof EventSource === 'undefined') {
      return;
    }
    teardown();

    const es = new EventSource('api/v1/events/stream', {
      withCredentials: true,
    });
    source = es;

    es.onopen = () => {
      connected.value = true;
      retryCount = 0;
    };

    es.addEventListener('status', (e) => {
      try {
        statusData.value = JSON.parse((e as MessageEvent).data);
      } catch {
        // Ignore malformed frames; the next tick will retry.
      }
    });

    es.addEventListener('downloader', (e) => {
      try {
        downloaderData.value = JSON.parse((e as MessageEvent).data);
      } catch {
        // Ignore malformed frames; the next tick will retry.
      }
    });

    es.addEventListener('log', (e) => {
      logData.value = (e as MessageEvent).data;
    });

    // EventSource does not dispatch events with empty data, so the server pushes log_clear for an empty log
    es.addEventListener('log_clear', () => {
      logData.value = '';
    });

    es.addEventListener('log_append', (e) => {
      const text = (logData.value ?? '') + (e as MessageEvent).data;
      if (text.length <= LOG_MAX_CHARS) {
        logData.value = text;
        return;
      }
      // When over the cap, drop the oldest part and align to the next line start
      const tail = text.slice(text.length - LOG_MAX_CHARS);
      logData.value = tail.slice(tail.indexOf('\n') + 1);
    });

    es.addEventListener('update', (e) => {
      try {
        updateData.value = JSON.parse((e as MessageEvent).data);
      } catch {
        // Ignore malformed frames; the next tick will retry.
      }
    });

    es.addEventListener('notification', (e) => {
      try {
        notificationData.value = JSON.parse((e as MessageEvent).data);
      } catch {
        // Ignore malformed frames; the next tick will retry.
      }
    });

    es.addEventListener('bus', (e) => {
      try {
        const { kind, payload } = JSON.parse(
          (e as MessageEvent).data
        ) as BusEvent;
        // A failing callback must not affect other subscribers or later frames
        busListeners.get(kind)?.forEach((callback) => {
          try {
            callback(payload);
          } catch (error) {
            console.error(`bus listener for ${kind} failed`, error);
          }
        });
      } catch {
        // Ignore malformed frames.
      }
    });

    es.onerror = () => {
      teardown();
      scheduleReconnect();
    };
  }

  function stop() {
    clearTimeout(retryTimer);
    clearTimeout(hiddenTimer);
    suspended = false;
    retryCount = 0;
    teardown();
  }

  function onVisibilityChange() {
    clearTimeout(hiddenTimer);
    if (document.hidden) {
      hiddenTimer = setTimeout(() => {
        suspended = true;
        clearTimeout(retryTimer);
        teardown();
      }, HIDDEN_CLOSE_DELAY_MS);
    } else if (suspended) {
      suspended = false;
      retryCount = 0;
      if (isLoggedIn.value) connect();
    }
  }
  document.addEventListener('visibilitychange', onVisibilityChange);

  // The lifetime follows the login state, not the mount/unmount of a particular caller: this is a
  // singleton connection shared across components (createSharedComposable), so it cannot be bound to any one consumer's
  // onBeforeUnmount.
  watch(
    isLoggedIn,
    (loggedIn) => {
      if (loggedIn) {
        connect();
      } else {
        stop();
      }
    },
    { immediate: true }
  );

  return {
    connected,
    statusData,
    downloaderData,
    logData,
    updateData,
    notificationData,
    onBus,
  };
});

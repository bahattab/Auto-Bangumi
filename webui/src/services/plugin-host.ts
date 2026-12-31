import type { AbHost, AbHostApi } from '@autobangumi/plugin-ui';

type Method = 'get' | 'post' | 'put' | 'delete';

/** Host capabilities AbHost depends on; stubbed in tests, provided at runtime by usePluginHostDeps. */
export interface HostDeps {
  request: (
    method: Method,
    url: string,
    options: { params?: Record<string, unknown>; data?: unknown }
  ) => Promise<unknown>;
  locale: () => string;
  t: (key: string, params?: Record<string, unknown>) => string;
  isDark: () => boolean;
  tokens: () => Record<string, string>;
  toast: (message: string, kind: 'info' | 'error') => void;
  /** Subscribe to `kind` on the event bus (SSE `bus` frames); the callback receives the event payload */
  onBusEvent: (
    kind: string,
    callback: (payload: unknown) => void
  ) => () => void;
}

// Only used to resolve ``..``, ``%2e%2e``, ``//host`` and the like via URL; no request is made
const ORIGIN = 'http://plugin.invalid';
const API_ROOT = '/api/v1/';

/**
 * Turn a component's path into a request URL (document-relative, no leading ``/``, like other APIs).
 * Paths not starting with ``/`` are relative to ``/api/v1/plugins/<id>/``; host APIs starting with ``/api/v1/``
 * allow GET only. Anything out of bounds (``..``, other origins) throws.
 *
 * This guards against misuse, it is not a security boundary: components share the main site's origin and can run any JS.
 */
export function resolveApiUrl(
  pluginId: string,
  method: Method,
  path: string
): string {
  const prefix = `${API_ROOT}plugins/${encodeURIComponent(pluginId)}/`;
  const url = new URL(path, ORIGIN + prefix);
  const inside = url.origin === ORIGIN && url.pathname.startsWith(prefix);
  const publicRead =
    url.origin === ORIGIN &&
    method === 'get' &&
    url.pathname.startsWith(API_ROOT);
  if (!inside && !publicRead) {
    throw new Error(
      `plugin "${pluginId}" may not ${method.toUpperCase()} ${path}`
    );
  }
  return (url.pathname + url.search).slice(1);
}

/**
 * Build the AbHost injected into a plugin component. The returned dispose unsubscribes all of the component's events;
 * call it when the component unmounts.
 */
export function createAbHost(
  pluginId: string,
  deps: HostDeps
): { host: AbHost; dispose: () => void } {
  const subscriptions = new Set<() => void>();

  const call = (
    method: Method,
    path: string,
    options: { params?: Record<string, unknown>; data?: unknown } = {}
  ) => {
    // Synchronous throws become rejections too, so callers just use await / catch
    try {
      return deps.request(
        method,
        resolveApiUrl(pluginId, method, path),
        options
      );
    } catch (error) {
      return Promise.reject(error);
    }
  };

  const api: AbHostApi = {
    get: <T>(path: string, params?: Record<string, unknown>) =>
      call('get', path, { params }) as Promise<T>,
    post: <T>(path: string, body?: unknown) =>
      call('post', path, { data: body }) as Promise<T>,
    put: <T>(path: string, body?: unknown) =>
      call('put', path, { data: body }) as Promise<T>,
    delete: <T>(path: string) => call('delete', path) as Promise<T>,
  };

  const host: AbHost = {
    pluginId,
    api,
    i18n: {
      get locale() {
        return deps.locale();
      },
      t: (key, params) => deps.t(key, params),
    },
    theme: {
      // Follows the host's light/dark switching, so use a getter rather than a snapshot
      get mode() {
        return deps.isDark() ? 'dark' : 'light';
      },
      get tokens() {
        return deps.tokens();
      },
    },
    toast: (message, kind = 'info') => deps.toast(message, kind),
    events: {
      on(kind, callback) {
        const off = deps.onBusEvent(kind, callback);
        const unsubscribe = () => {
          off();
          subscriptions.delete(unsubscribe);
        };
        subscriptions.add(unsubscribe);
        return unsubscribe;
      },
    },
  };

  return {
    host,
    dispose: () => [...subscriptions].forEach((unsubscribe) => unsubscribe()),
  };
}

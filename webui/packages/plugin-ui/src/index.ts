/**
 * Host interface for AutoBangumi frontend plugin components (design doc §3.8).
 *
 * A plugin ships ES modules under `web/` that define the custom elements declared
 * in the `[[plugin.ui]]` manifest section. After creating an element, the host sets
 * its `host` and `context` properties and then inserts it into the document.
 * Components interact with the host only through `host`, never directly with the
 * host's axios, store or global variables.
 *
 * These interfaces may change during 4.0 (ab_sdk 0.x).
 */

/** Frontend slots. */
export type UiSlot =
  | 'settings.section'
  | 'bangumi.detail.tab'
  | 'bangumi.card.action'
  | 'page'
  | 'dashboard.widget';

/** An item of `GET /api/v1/plugins/ui`: a slot declared by an enabled plugin. */
export interface PluginUiSlot {
  plugin_id: string;
  slot: UiSlot;
  /** Custom element name, starting with `ab-plugin-` */
  element: string;
  /** Relative to the plugin root (`web/...`); the module URL is `/api/v1/plugins/<plugin_id>/<entry>` */
  entry: string;
  /** Title per language, e.g. `{ 'zh-CN': '手动选种', 'en-US': 'Manual pick' }` */
  title: Record<string, string>;
}

/** Context passed to the component in each slot. */
export interface AbSlotContext {
  'settings.section': Record<string, never>;
  'bangumi.detail.tab': { bangumiId: number };
  'bangumi.card.action': { bangumiId: number };
  page: Record<string, never>;
  'dashboard.widget': Record<string, never>;
}

/**
 * Authenticated requests. Paths not starting with `/` are relative to the plugin's
 * own route prefix `/api/v1/plugins/<pluginId>/`; host APIs starting with
 * `/api/v1/` allow GET only. Resolves with the response body (parsed JSON) and
 * rejects on a non-2xx status.
 */
export interface AbHostApi {
  get: <T = unknown>(
    path: string,
    params?: Record<string, unknown>
  ) => Promise<T>;
  post: <T = unknown>(path: string, body?: unknown) => Promise<T>;
  put: <T = unknown>(path: string, body?: unknown) => Promise<T>;
  delete: <T = unknown>(path: string) => Promise<T>;
}

export interface AbHost {
  pluginId: string;
  api: AbHostApi;
  i18n: {
    /** Current language, e.g. `zh-CN`, `en-US` */
    locale: string;
    /** Host UI strings; returns the key itself if not found */
    t: (key: string, params?: Record<string, unknown>) => string;
  };
  theme: {
    mode: 'light' | 'dark';
    /** Current values of the `--ab-*` variables (see tokens.css) */
    tokens: Record<string, string>;
  };
  toast: (message: string, kind?: 'info' | 'error') => void;
  events: {
    /**
     * Subscribe to events of `kind` on the host event bus (SSE `bus` frames). The
     * callback receives the event fields (the dataclass as an object, without
     * `kind`). Returns an unsubscribe function; the host also removes all of a
     * component's subscriptions when it is unmounted.
     */
    on: (kind: string, callback: (payload: unknown) => void) => () => void;
  };
}

/** Properties the host sets on a plugin element before inserting it. */
export interface AbPluginElement<
  S extends UiSlot = UiSlot,
> extends HTMLElement {
  host: AbHost;
  context: AbSlotContext[S];
}

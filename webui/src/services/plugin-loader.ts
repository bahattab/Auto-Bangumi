import type { PluginUiSlot } from '@autobangumi/plugin-ui';

type Importer = (url: string) => Promise<unknown>;

const loading = new Map<string, Promise<unknown>>();

// import() resolves relative URLs against the "current script", so resolve to an absolute URL against the document first
export function moduleUrl(ui: Pick<PluginUiSlot, 'plugin_id' | 'entry'>) {
  return new URL(
    `api/v1/plugins/${encodeURIComponent(ui.plugin_id)}/${ui.entry}`,
    document.baseURI
  ).href;
}

// Custom element names are document-global. Record which plugin's script defined each name;
// a mount point accepts only elements its own plugin defined, not ones another plugin defined first (or that a guard skipped).
const owners = new Map<string, string>();
const PLUGIN_FRAME = /\/plugins\/([^/]+)\/web\//;
let tracking = false;

// Must be installed before any plugin code runs; the definer is the nearest plugin script URL in the call stack
function trackDefinitions() {
  if (tracking) return;
  tracking = true;
  const define = customElements.define.bind(customElements);
  customElements.define = (name, ctor, options) => {
    define(name, ctor, options);
    const frame = new Error(name).stack?.match(PLUGIN_FRAME);
    if (frame) owners.set(name, decodeURIComponent(frame[1]));
  };
}

/**
 * Import the mount point's module and check the custom element is defined. Each module is imported once;
 * failures are not cached (reopening the page retries after the plugin is fixed).
 */
export async function loadPluginElement(
  ui: PluginUiSlot,
  importer: Importer = (url) => import(/* @vite-ignore */ url)
): Promise<void> {
  trackDefinitions();
  const url = moduleUrl(ui);
  let pending = loading.get(url);
  if (!pending) {
    pending = importer(url);
    loading.set(url, pending);
    pending.catch(() => loading.delete(url));
  }
  await pending;
  const owner = owners.get(ui.element);
  if (owner && owner !== ui.plugin_id) {
    throw new Error(
      `custom element <${ui.element}> is defined by plugin ${owner}`
    );
  }
  if (!customElements.get(ui.element)) {
    throw new Error(`custom element <${ui.element}> is not defined`);
  }
}

type ErrorListener = (error: unknown) => void;

const errorListeners = new Map<string, Set<ErrorListener>>();

function blame(source: unknown, error: unknown) {
  if (typeof source !== 'string') return;
  for (const [pluginId, listeners] of errorListeners) {
    if (source.includes(`/plugins/${encodeURIComponent(pluginId)}/web/`)) {
      listeners.forEach((listener) => listener(error));
    }
  }
}

function onWindowError(event: ErrorEvent) {
  blame(event.filename || event.error?.stack, event.error ?? event.message);
}

function onRejection(event: PromiseRejectionEvent) {
  blame(event.reason?.stack, event.reason);
}

/**
 * Errors thrown by plugin components in custom element callbacks, event handlers or Promises do not
 * propagate back to the host through append; they only surface as error / unhandledrejection on window.
 * Attribute them to the plugin by script URL (``/plugins/<id>/web/``).
 * Returns a function that removes the listeners.
 */
export function watchPluginErrors(
  pluginId: string,
  listener: ErrorListener
): () => void {
  if (errorListeners.size === 0) {
    window.addEventListener('error', onWindowError);
    window.addEventListener('unhandledrejection', onRejection);
  }
  const listeners = errorListeners.get(pluginId) ?? new Set();
  listeners.add(listener);
  errorListeners.set(pluginId, listeners);

  return () => {
    listeners.delete(listener);
    if (listeners.size === 0) errorListeners.delete(pluginId);
    if (errorListeners.size === 0) {
      window.removeEventListener('error', onWindowError);
      window.removeEventListener('unhandledrejection', onRejection);
    }
  };
}

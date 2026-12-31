import type { PluginUiSlot, UiSlot } from '@autobangumi/plugin-ui';
import { apiPlugins } from '@/api/plugins';

const slots = ref<PluginUiSlot[]>([]);
const loaded = ref(false);
const loadFailed = ref(false);
let requested = false;

/** Re-fetch the frontend mount points of enabled plugins; call after enabling/disabling plugins. */
export async function refreshPluginUi() {
  requested = true;
  loadFailed.value = false;
  try {
    slots.value = await apiPlugins.ui();
    loaded.value = true;
  } catch {
    // Not logged in or request failed: keep current state, retry on next use
    requested = false;
    loadFailed.value = true;
  }
}

/**
 * Mount point list, fetched on first use; only trustworthy once `loaded` is true.
 * `loadFailed` true means the request failed, so the page can offer a retry.
 */
export function usePluginUi() {
  if (!requested) refreshPluginUi();
  return { slots, loaded, loadFailed };
}

/** All plugin components on a given mount point. */
export function useUiSlots(slot: UiSlot) {
  const { slots: all } = usePluginUi();
  return computed(() => all.value.filter((s) => s.slot === slot));
}

/**
 * Plugin pages for navigation: one item per plugin (its first page mount point). Pages of the same plugin
 * share the /plugins/<id> route, so listing each would give duplicate entries.
 */
export function usePluginPages() {
  const pages = useUiSlots('page');
  return computed(() =>
    pages.value.filter(
      (ui, i, all) => all.findIndex((s) => s.plugin_id === ui.plugin_id) === i
    )
  );
}

/** Pick the title for the current language: `zh-CN` → `en-US` → the first one. */
export function slotTitle(ui: PluginUiSlot, locale: string): string {
  return ui.title[locale] ?? ui.title['en-US'] ?? Object.values(ui.title)[0];
}

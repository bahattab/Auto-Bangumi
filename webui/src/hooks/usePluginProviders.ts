import type { PluginProviders } from '#/plugins';
import { apiPlugins } from '@/api/plugins';

const providers = ref<PluginProviders>({
  downloader: [],
  notifier: [],
  search_site: [],
  metadata_provider: [],
  rename_strategy: [],
});
let loaded = false;

/** Re-fetch plugin Provider ids; call after enabling/disabling or configuring plugins. */
export async function refreshPluginProviders() {
  loaded = true;
  try {
    providers.value = await apiPlugins.providers();
  } catch {
    loaded = false;
  }
}

/**
 * Downloader / notification channel / search site / metadata source / renaming method ids from plugins, merged into settings dropdowns.
 * Fetched on first use; on failure (e.g. not logged in) stays empty without affecting built-in options.
 */
export function usePluginProviders() {
  if (!loaded) refreshPluginProviders();
  return providers;
}

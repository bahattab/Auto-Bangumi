import { refreshPluginProviders } from '@/hooks/usePluginProviders';
import { refreshPluginUi } from '@/hooks/usePluginUi';

/** Incremented on every change to the plugin set; KeepAlive-cached pages use it on re-entry to decide whether to reload */
export const pluginSetVersion = ref(0);

/**
 * Call after plugin install, uninstall, enable/disable or config change: syncs the config store's plugins section (refreshing only
 * the fields saved by the plugin card, keeping unsaved downloader instance and slots edits), downloader/notification channel
 * candidates and plugin frontend mount points.
 */
export async function refreshPluginState() {
  pluginSetVersion.value++;
  // The change already took effect on the server; a failure here is not an operation failure, it syncs on next load
  await Promise.allSettled([
    useConfigStore().refreshGroup('plugins', [
      'allow_unsigned',
      'enabled',
      'options',
    ]),
    refreshPluginProviders(),
    refreshPluginUi(),
  ]);
}

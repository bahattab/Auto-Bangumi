import type { PluginUiSlot } from '@autobangumi/plugin-ui';
import type { CatalogEntry, PluginProviders, PluginsOverview } from '#/plugins';

export const apiPlugins = {
  /** Discovered plugins with status, config schema and current (masked) config */
  async list() {
    const { data } = await axios.get<PluginsOverview>('api/v1/plugins');
    return data;
  },

  /** Enable/disable a plugin or change its config; the backend re-applies it right after saving */
  async update(
    id: string,
    body: { enabled?: boolean; options?: Record<string, unknown> }
  ) {
    const { data } = await axios.put<PluginsOverview>(
      `api/v1/plugins/${encodeURIComponent(id)}`,
      body
    );
    return data;
  },

  async updateSettings(allowUnsigned: boolean) {
    const { data } = await axios.put<PluginsOverview>(
      'api/v1/plugins/settings',
      { allow_unsigned: allowUnsigned }
    );
    return data;
  },

  /** Signed catalog; an unreachable catalog (502) is reported in-page by the caller, no global toast */
  async catalog() {
    const { data } = await axios.get<CatalogEntry[]>('api/v1/plugins/catalog', {
      silent: true,
    });
    return data;
  },

  /** Install or upgrade a plugin from the signed catalog; the backend enables it after install and rejects a version mismatch */
  async install(id: string, version: string) {
    const { data } = await axios.post<PluginsOverview>(
      `api/v1/plugins/${encodeURIComponent(id)}/install`,
      null,
      { params: { version } }
    );
    return data;
  },

  /** Uninstall a plugin installed from the signed catalog (the backend refuses built-in, local, pip and LLM plugins) */
  async uninstall(id: string) {
    const { data } = await axios.delete<PluginsOverview>(
      `api/v1/plugins/${encodeURIComponent(id)}`
    );
    return data;
  },

  /** Frontend mount points declared by enabled plugins */
  async ui() {
    const { data } = await axios.get<PluginUiSlot[]>('api/v1/plugins/ui');
    return data;
  },

  /** Downloader / notification channel / search site ids provided by plugins */
  async providers() {
    const { data } = await axios.get<PluginProviders>(
      'api/v1/plugins/providers'
    );
    return data;
  },
};

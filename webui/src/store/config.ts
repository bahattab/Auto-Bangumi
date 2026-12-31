import { type Config, initConfig } from '#/config';
import { dirtyConfigGroups } from '@/utils/config-diff';

export const useConfigStore = defineStore('config', () => {
  const config = ref<Config>(initConfig);
  // Snapshot from the last server load / successful save, used for dirty comparison
  const savedConfig = ref<Config>(initConfig);
  const lastSaveError = ref<unknown>(null);

  const dirtyGroups = computed(() =>
    dirtyConfigGroups(savedConfig.value, config.value)
  );
  const isDirty = computed(() => dirtyGroups.value.length > 0);

  function snapshot() {
    savedConfig.value = JSON.parse(JSON.stringify(config.value));
  }

  async function getConfig() {
    const res = await apiConfig.getConfig();
    config.value = res;
    snapshot();
  }

  const { execute: set } = useApi(apiConfig.updateConfig, {
    showMessage: true,
    onSuccess() {
      // Restart after saving config to apply the latest configuration
      const { restart } = useProgramStore();
      restart();
    },
  });

  const setConfig = async () => {
    const result = await set(config.value);
    lastSaveError.value = result.ok ? null : result.error;
    if (result.ok) {
      snapshot();
    }
    return result;
  };

  /**
   * After a config section is saved elsewhere (e.g. plugin cards via the /plugins API), refresh both the edit state
   * and the snapshot with server values, so a later global save does not overwrite it with stale values.
   * Only ``fields`` are refreshed; other unsaved edits in the section (e.g. downloader instances) are kept.
   */
  async function refreshGroup<Tkey extends keyof Config>(
    key: Tkey,
    fields: (keyof Config[Tkey])[]
  ) {
    const res = await apiConfig.getConfig();
    for (const field of fields) {
      config.value[key][field] = res[key][field];
      savedConfig.value[key][field] = JSON.parse(
        JSON.stringify(res[key][field])
      );
    }
  }

  function getSettingGroup<Tkey extends keyof Config>(key: Tkey) {
    return computed<Config[Tkey]>({
      get() {
        return config.value[key];
      },
      set(newVal) {
        config.value[key] = newVal;
      },
    });
  }

  return {
    config,
    savedConfig,
    lastSaveError,
    dirtyGroups,
    isDirty,
    getConfig,
    setConfig,
    getSettingGroup,
    refreshGroup,
  };
});

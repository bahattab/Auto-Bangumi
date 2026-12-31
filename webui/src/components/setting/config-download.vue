<script lang="ts" setup>
import { Plus, Trash } from '@lucide/vue';
import type { DownloaderOptions, DownloaderType } from '#/config';
import type { SettingItem } from '#/components';
import { useConfirm } from '@/hooks/useConfirm';
import { usePluginProviders } from '@/hooks/usePluginProviders';

const { t } = useMyI18n();
const { confirm } = useConfirm();
const configStore = useConfigStore();
const { getSettingGroup } = configStore;

const plugins = getSettingGroup('plugins');
const downloaders = computed(() =>
  plugins.value.instances.filter((i) => i.point === 'downloader')
);
// Instance being edited, defaulting to the default instance (plugins.slots.downloader)
const editingId = ref(plugins.value.slots.downloader);
const downloader = computed(
  () =>
    downloaders.value.find((i) => i.id === editingId.value) ??
    downloaders.value.find((i) => i.id === plugins.value.slots.downloader)
);

const newId = ref('');
const idValid = computed(() => /^[\w-]+$/.test(newId.value));
const idTaken = computed(() =>
  plugins.value.instances.some((i) => i.id === newId.value)
);
const canAdd = computed(() => idValid.value && !idTaken.value);
// Explain why when the input is non-empty and unusable
const idError = computed(() => {
  if (!newId.value) return '';
  if (!idValid.value) return t('config.downloader_set.id_invalid');
  return idTaken.value ? t('config.downloader_set.id_taken') : '';
});

// Blank options; reset when switching to a new type, so credentials of the old type
// don't carry over
function defaultOptions() {
  return {
    host: '',
    username: '',
    password: '',
    path: '/downloads/Bangumi',
    ssl: false,
  } satisfies DownloaderOptions;
}

// Switching back to the saved type restores the saved options (the backend restores the
// masked password on save),
// otherwise switching away and back would clear the saved credentials
function setProvider(provider: string) {
  const current = downloader.value;
  if (!current || current.provider === provider) return;
  const saved = configStore.savedConfig.plugins.instances.find(
    (i) => i.id === current.id
  );
  current.provider = provider;
  current.options =
    saved?.provider === provider
      ? JSON.parse(JSON.stringify(saved.options))
      : defaultOptions();
}

function addInstance() {
  if (!canAdd.value) return;
  plugins.value.instances.push({
    id: newId.value,
    point: 'downloader',
    provider: 'qbittorrent',
    options: defaultOptions(),
  });
  editingId.value = newId.value;
  newId.value = '';
}

async function removeInstance(id: string) {
  const ok = await confirm({
    title: t('config.downloader_set.delete'),
    body: t('config.downloader_set.delete_confirm', { id }),
    confirmText: t('config.downloader_set.delete'),
    danger: true,
  });
  if (!ok) return;
  plugins.value.instances = plugins.value.instances.filter((i) => i.id !== id);
  if (editingId.value === id) editingId.value = plugins.value.slots.downloader;
}
const builtinTypes: DownloaderType = ['qbittorrent', 'aria2'];
// Built-in downloaders show the product name; plugin-provided ids are labelled as from
// a plugin
const builtinLabels: Record<string, string> = {
  qbittorrent: 'qBittorrent',
  aria2: 'aria2',
};
function providerLabel(id: string) {
  return builtinLabels[id] ?? t('config.downloader_set.plugin_label', { id });
}
const pluginProviders = usePluginProviders();
// Plugin-provided downloader ids are appended after the built-in options
const downloaderType = computed(() =>
  [...builtinTypes, ...pluginProviders.value.downloader].map((value, id) => ({
    id,
    value,
    label: providerLabel(value),
  }))
);

const allItems = computed<SettingItem<DownloaderOptions>[]>(() => [
  {
    configKey: 'host',
    label: () => t('config.downloader_set.host'),
    type: 'input',
    prop: {
      type: 'text',
      placeholder: '127.0.0.1:8080',
    },
  },
  {
    configKey: 'username',
    label: () => t('config.downloader_set.username'),
    type: 'input',
    prop: {
      type: 'text',
      placeholder: 'admin',
    },
  },
  {
    configKey: 'password',
    label: () => t('config.downloader_set.password'),
    type: 'input',
    prop: {
      type: 'password',
      autocomplete: 'off',
    },
    bottomLine: true,
  },
  {
    configKey: 'path',
    label: () => t('config.downloader_set.path'),
    type: 'input',
    prop: {
      type: 'text',
      placeholder: '/downloads/Bangumi',
    },
  },
  {
    configKey: 'ssl',
    label: () => t('config.downloader_set.ssl'),
    type: 'switch',
  },
]);
// aria2 authenticates with an RPC secret and uses no username
const items = computed(() =>
  allItems.value.filter(
    (i) =>
      !(downloader.value?.provider === 'aria2' && i.configKey === 'username')
  )
);
</script>

<template>
  <ab-fold-panel :title="$t('config.downloader_set.title')">
    <div class="instance-list">
      <div
        v-for="i in downloaders"
        :key="i.id"
        :data-instance="i.id"
        class="instance-row"
        :class="{ 'is-editing': i.id === downloader?.id }"
      >
        <ab-button
          variant="ghost"
          size="sm"
          class="instance-main"
          :aria-pressed="i.id === downloader?.id"
          @click="editingId = i.id"
        >
          <span class="instance-id">{{ i.id }}</span>
          <span class="instance-meta">{{
            i.options.host
              ? `${providerLabel(i.provider)} · ${i.options.host}`
              : providerLabel(i.provider)
          }}</span>
        </ab-button>
        <span v-if="i.id === plugins.slots.downloader" class="instance-default">
          {{ $t('config.downloader_set.default') }}
        </span>
        <template v-else>
          <ab-button
            size="sm"
            variant="ghost"
            data-action="set-default"
            @click="plugins.slots.downloader = i.id"
          >
            {{ $t('config.downloader_set.set_default') }}
          </ab-button>
          <ab-icon-button
            size="sm"
            data-action="delete"
            :label="$t('config.downloader_set.delete')"
            @click="removeInstance(i.id)"
          >
            <Trash :size="16" />
          </ab-icon-button>
        </template>
      </div>
      <div class="instance-add" data-new-instance>
        <ab-field
          :label="$t('config.downloader_set.new_id')"
          :description="$t('config.downloader_set.new_id_hint')"
          :error="idError"
        >
          <!-- Button and input form one control: always on the same row, vertically
               centered -->
          <div class="instance-add-control">
            <ab-input v-model="newId" @keyup.enter="addInstance" />
            <ab-button
              size="sm"
              data-action="add"
              :disabled="!canAdd"
              @click="addInstance"
            >
              <Plus :size="16" />
              {{ $t('config.downloader_set.add') }}
            </ab-button>
          </div>
        </ab-field>
      </div>
    </div>

    <div v-if="downloader" class="space-y-8">
      <ab-alert v-if="downloader.provider === 'aria2'">
        {{ $t('config.downloader_set.aria2_hint') }}
      </ab-alert>

      <ab-setting
        :data="downloader.provider"
        :label="() => t('config.downloader_set.type')"
        type="select"
        css="w-115"
        :prop="{ items: downloaderType }"
        @update:data="setProvider"
      />
      <ab-setting
        v-for="i in items"
        :key="i.configKey"
        v-bind="i"
        v-model:data="downloader.options[i.configKey]"
      />
    </div>
  </ab-fold-panel>
</template>

<style lang="scss" scoped>
.instance-list {
  display: flex;
  flex-direction: column;
  gap: 4px;
  margin-bottom: 16px;
}

.instance-row {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 4px 8px;
  border-radius: var(--radius-sm);

  &.is-editing {
    background: var(--color-primary-light);
  }
}

.instance-main {
  flex: 1;
  min-width: 0;
  justify-content: flex-start;
  gap: 12px;
  color: var(--color-text);
}

.instance-id {
  font-weight: 500;
}

.instance-meta,
.instance-default {
  font-family: var(--font-mono);
  font-size: 12px;
  color: var(--color-text-secondary);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.instance-add {
  margin-top: 4px;
}

.instance-add-control {
  display: flex;
  align-items: center;
  gap: 8px;

  :deep(.ab-input) {
    flex: 1 1 auto;
    min-width: 0;
  }
}
</style>

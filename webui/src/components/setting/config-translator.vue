<script lang="ts" setup>
import type { Translator } from '#/config';
import type { SettingItem } from '#/components';

const { t } = useMyI18n();
const { getSettingGroup } = useConfigStore();

const translator = getSettingGroup('translator');

const items: SettingItem<Translator>[] = [
  {
    configKey: 'enable',
    label: () => t('config.translator_set.enable'),
    type: 'switch',
  },
  {
    configKey: 'base_url',
    label: () => t('config.translator_set.base_url'),
    type: 'input',
    prop: {
      type: 'text',
      placeholder: 'http://127.0.0.1:5000',
    },
  },
  {
    configKey: 'api_key',
    label: () => t('config.translator_set.api_key'),
    type: 'input',
    prop: {
      type: 'password',
      autocomplete: 'off',
    },
  },
];
</script>

<template>
  <ab-fold-panel :title="$t('config.translator_set.title')">
    <div class="space-y-8">
      <p class="hint">{{ $t('config.translator_set.hint') }}</p>
      <ab-setting
        v-for="i in items"
        :key="i.configKey"
        v-bind="i"
        v-model:data="translator[i.configKey]"
      />
    </div>
  </ab-fold-panel>
</template>

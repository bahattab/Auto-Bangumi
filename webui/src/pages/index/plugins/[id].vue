<script lang="ts" setup>
import type { PluginUiSlot } from '@autobangumi/plugin-ui';
import PluginSlot from '@/components/plugin-slot.vue';
import { refreshPluginUi, slotTitle, usePluginUi } from '@/hooks/usePluginUi';

definePage({
  name: 'Plugin',
});

// Standalone page provided by a plugin via the page mount point; if a plugin declares several, take the first
const route = useRoute('Plugin');
const { slots, loaded, loadFailed } = usePluginUi();
const { lang } = useMyI18n();
const { isMobile } = useBreakpointQuery();
// While fading out, useRoute() is already the next route: read the param only while this route is active, else keep the previous value
const ui = computed<PluginUiSlot | undefined>((prev) =>
  route.name !== 'Plugin'
    ? prev
    : slots.value.find(
        (s) => s.slot === 'page' && s.plugin_id === route.params.id
      )
);
// Same as above: keep the previous id while leaving, so the title does not change during the fade
const pluginId = computed<string>((prev) =>
  route.name !== 'Plugin' ? (prev ?? '') : route.params.id
);
</script>

<template>
  <div class="page-plugin">
    <!-- ab-page-title is hidden on phones, so the page shows its own title -->
    <!-- Matches pageTitle in index.vue: use the id as title when the plugin does not exist -->
    <h1
      v-if="isMobile && (ui || loaded || loadFailed)"
      class="page-plugin__title"
    >
      {{ ui ? slotTitle(ui, lang) : pluginId }}
    </h1>
    <PluginSlot v-if="ui" :key="`${ui.plugin_id}:${ui.element}`" :ui="ui" />
    <ab-empty
      v-else-if="loaded"
      :title="$t('plugin.page_missing')"
      :description="$t('plugin.page_missing_hint')"
    />
    <ab-empty v-else-if="loadFailed" :title="$t('plugin.load_failed_page')">
      <template #action>
        <ab-button size="sm" @click="refreshPluginUi">
          {{ $t('plugin.retry') }}
        </ab-button>
      </template>
    </ab-empty>
    <ab-skeleton v-else preset="lines" />
  </div>
</template>

<style lang="scss" scoped>
.page-plugin {
  flex-grow: 1;
  min-height: 0;
  overflow: auto;
}

.page-plugin__title {
  margin: 0 0 12px;
  font-size: 18px;
  font-weight: 650;
}
</style>

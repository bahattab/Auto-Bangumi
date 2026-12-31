<script lang="ts" setup>
import type { AbPluginElement, PluginUiSlot } from '@autobangumi/plugin-ui';
import { tokensCss, usePluginHostDeps } from '@/hooks/usePluginHostDeps';
import { loadPluginElement, watchPluginErrors } from '@/services/plugin-loader';
import { createAbHost } from '@/services/plugin-host';

// Frontend mount point (design doc 3.8): import the plugin module, create the custom
// element it
// declares inside a Shadow DOM, set host / context, then insert it into the document.
// On load failure,
// an undefined element or a runtime error, only this mount point shows a failure
// notice; the rest of the page is unaffected.
const props = defineProps<{
  ui: PluginUiSlot;
  context?: Record<string, unknown>;
}>();

const container = useTemplateRef<HTMLElement>('container');
const failed = ref(false);
const loading = ref(true);
const reason = ref('');
const hostDeps = usePluginHostDeps();

let generation = 0;
let teardown: (() => void) | null = null;

function fail(error: unknown) {
  // No `[plugin:id]`-style template string: UnoCSS would treat it as an
  // arbitrary-property rule
  console.error('plugin component failed:', props.ui.plugin_id, error);
  failed.value = true;
  loading.value = false;
  reason.value = error instanceof Error ? error.message : String(error ?? '');
  teardown?.();
  teardown = null;
}

async function mount() {
  const target = container.value;
  if (!target) return;
  const current = ++generation;
  failed.value = false;
  loading.value = true;
  try {
    await loadPluginElement(props.ui);
    // Unmounted or the context changed while awaiting the import: discard this attempt
    if (current !== generation) return;

    const { host, dispose } = createAbHost(
      props.ui.plugin_id,
      hostDeps(target)
    );
    const element = document.createElement(props.ui.element) as AbPluginElement;
    element.host = host;
    element.context = { ...props.context } as never;

    // Wrapper Shadow DOM: isolates the host's global styles and provides the --ab-*
    // theme variables
    const root = target.shadowRoot ?? target.attachShadow({ mode: 'open' });
    const style = document.createElement('style');
    style.textContent = tokensCss;
    root.replaceChildren(style);

    const stopWatching = watchPluginErrors(props.ui.plugin_id, fail);
    teardown = () => {
      stopWatching();
      dispose();
      root.replaceChildren();
    };
    root.append(element);
    loading.value = false;
  } catch (error) {
    fail(error);
  }
}

// The browser caches modules that failed to evaluate (the plugin loader only discards
// the failed Promise),
// so re-importing in place cannot recover; only a page reload can
function reload() {
  location.reload();
}

function unmount() {
  generation += 1;
  teardown?.();
  teardown = null;
}

onMounted(mount);
onBeforeUnmount(unmount);
// Recreate the element when the context (e.g. anime id) changes, so the component
// needn't watch it
watch(
  () => JSON.stringify(props.context ?? {}),
  () => {
    unmount();
    mount();
  }
);
</script>

<template>
  <div class="plugin-slot" :aria-busy="loading">
    <ab-skeleton v-if="loading" preset="lines" :count="2" />
    <ab-alert v-if="failed" type="danger" :title="$t('plugin.load_failed')">
      <span class="plugin-slot__id">{{ ui.plugin_id }}</span>
      {{ $t('plugin.load_failed_hint') }}
      <span v-if="reason" class="plugin-slot__reason">{{ reason }}</span>
      <template #action>
        <ab-button size="sm" @click="reload">
          {{ $t('plugin.reload') }}
        </ab-button>
      </template>
    </ab-alert>
    <div v-show="!failed" ref="container" class="plugin-slot__body" />
  </div>
</template>

<style lang="scss" scoped>
.plugin-slot {
  min-width: 0;
}

.plugin-slot__id {
  font-family: var(--font-mono);
}

// The reason (usually a URL or exception message) gets its own line; long strings may
// wrap anywhere
.plugin-slot__reason {
  display: block;
  margin-top: 4px;
  color: var(--color-text-secondary);
  font-family: var(--font-mono);
  font-size: 12px;
  overflow-wrap: anywhere;
}
</style>

<script lang="ts" setup>
import { computed, inject } from 'vue';
import { NSelect } from 'naive-ui';
import type { SelectOption } from 'naive-ui';
import { abFieldInjectionKey } from './ab-field.vue';
import type { SelectItem } from '#/components';

// Unified NSelect wrapper: option normalization + ab-field aria wiring are defined once
// here.
const {
  items,
  options,
  placeholder = '',
  disabled = false,
  error = false,
} = defineProps<{
  /** Accepts a mix of string and {label?, value} (the old ab-setting format) */
  items?: Array<SelectItem | string>;
  /** Pass options directly when already in naive format */
  options?: SelectOption[];
  placeholder?: string;
  disabled?: boolean;
  error?: boolean;
  ariaLabel?: string;
}>();

const model = defineModel<string | number | null>({ default: null });

const field = inject(abFieldInjectionKey, null);

const normalizedOptions = computed<SelectOption[]>(() => {
  if (options) return options;
  return (items ?? []).map((item) =>
    typeof item === 'object'
      ? { label: item.label ?? String(item.value), value: item.value }
      : { label: item, value: item }
  );
});

const invalid = computed(() => error || field?.invalid.value === true);

const menuProps = { role: 'listbox' } as const;

function optionNodeProps() {
  return { role: 'option' };
}
</script>

<template>
  <NSelect
    v-model:value="model"
    class="ab-select"
    :class="{ 'ab-select--error': invalid }"
    :options="normalizedOptions"
    :placeholder="placeholder"
    :disabled="disabled"
    role="combobox"
    aria-haspopup="listbox"
    :aria-label="ariaLabel"
    :aria-labelledby="field?.labelId"
    :aria-describedby="field?.describedBy.value"
    :menu-props="menuProps"
    :node-props="optionNodeProps"
  />
</template>

<style lang="scss" scoped>
.ab-select {
  max-width: 100%;

  // Same 44px hit area as ab-input and ab-button on touch (naive writes --n-height as
  // an inline style)
  @include forTouch {
    :deep(.n-base-selection) {
      --n-height: var(--touch-target) !important;
    }
  }

  &--error {
    :deep(.n-base-selection) {
      --n-border: 1px solid var(--color-danger) !important;
    }
  }
}
</style>

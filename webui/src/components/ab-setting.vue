<script lang="ts" setup>
import AbField from './basic/ab-field.vue';
import AbInput from './basic/ab-input.vue';
import AbSelect from './basic/ab-select.vue';
import AbSwitch from './basic/ab-switch.vue';
import AbTagsInput from './basic/ab-tags-input.vue';
import type { AbSettingProps, SelectItem } from '#/components';

// Settings row: ab-field (label/description/error/aria) combined with the matching
// control.
const {
  css = '',
  bottomLine = false,
  description = '',
  error = '',
  required = false,
  label,
} = defineProps<AbSettingProps>();

const data = defineModel<any>('data');

const labelText = computed(() =>
  typeof label === 'function' ? label() : label
);

// The old component allowed v-model to bind an object (SelectItem); read its .value,
// and write back a string (config values are all strings)
const selectValue = computed<string | number | null>({
  get() {
    return typeof data.value === 'object' && data.value !== null
      ? (data.value as SelectItem).value
      : data.value;
  },
  set(value) {
    data.value = value;
  },
});
</script>

<template>
  <div
    class="setting-item"
    :class="{ 'setting-item--tags': type === 'dynamic-tags' && data?.length }"
  >
    <AbField
      :label="label"
      :description="description"
      :error="error"
      :required="required"
    >
      <AbSwitch
        v-if="type === 'switch'"
        v-model="data"
        :class="css"
        :aria-label="labelText"
      />

      <AbSelect
        v-else-if="type === 'select'"
        v-model="selectValue"
        :items="prop?.items ?? []"
        :class="css"
        class="setting-select"
        :aria-label="labelText"
      />

      <AbInput
        v-else-if="type === 'input'"
        v-model="data"
        :class="css"
        :type="prop?.type"
        :placeholder="prop?.placeholder"
        :min="prop?.min"
        :max="prop?.max"
        :autocomplete="prop?.autocomplete"
      />

      <div v-else-if="type === 'dynamic-tags'" class="dynamic-tags-wrapper">
        <AbTagsInput
          v-model="data"
          :aria-label="labelText"
          :placeholder="prop?.placeholder"
        />
      </div>
    </AbField>

    <div v-if="bottomLine" class="setting-divider" />
  </div>
</template>

<style lang="scss" scoped>
.setting-item {
  width: 100%;

  // Prevent fixed-width inputs from causing horizontal overflow on mobile
  :deep(input),
  :deep(select),
  :deep(.n-select),
  :deep(.n-input),
  :deep(.ab-input) {
    max-width: 100%;
  }
}

.setting-divider {
  height: 1px;
  background: var(--color-border);
  margin-top: 12px;
}

// With a label the control takes two rows (label row + input): the label name aligns
// with the first row instead of centering on the whole block.
// The line height equals the ab-tag height (24px), so the text centers vertically with
// the tag row
.setting-item--tags {
  @include forTablet {
    :deep(.ab-field-main) {
      align-items: flex-start;
    }

    :deep(.ab-field-label) {
      line-height: 24px;
    }
  }
}

// Same width as ab-input (200px), so controls left-align across rows; tags wrap inside
// the box
.dynamic-tags-wrapper {
  width: 100%;

  @include forTablet {
    width: 200px;
  }
}
</style>

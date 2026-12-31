<script lang="ts" setup>
import AbField from './basic/ab-field.vue';

/**
 * A single numeric offset row: label + number input + optional action slot (e.g. an
 * “auto detect” button).
 * ab-add-rss uses it for episode_offset + the detect button, ab-edit-rule uses it for
 * the
 * two plain input rows season_offset / episode_offset.
 */
const props = defineProps<{
  label: string;
  modelValue: number;
}>();

const emit = defineEmits<{
  (e: 'update:modelValue', value: number): void;
}>();

// v-model.number proxy: parses exactly like a native input[type=number] with the
// .number modifier
const proxyValue = computed({
  get: () => props.modelValue,
  set: (value: number) => emit('update:modelValue', value),
});
</script>

<template>
  <AbField :label="label">
    <div class="offset-controls">
      <ab-input v-model="proxyValue" type="number" class="offset-input" />
      <slot name="action" />
    </div>
  </AbField>
</template>

<style lang="scss" scoped>
// Control column is as wide as other AbField rows (200px); with an action button the
// input narrows to make room
.offset-controls {
  display: flex;
  align-items: center;
  gap: 8px;
  width: 100%;

  @include forTablet {
    width: 200px;
  }
}

// Override the 200px min width AbField gives .ab-input, so the input makes room for the
// button
.offset-controls .ab-input.offset-input {
  flex: 1 1 0;
  min-width: 0;

  @include forTouch {
    height: var(--touch-target);
  }
}
</style>

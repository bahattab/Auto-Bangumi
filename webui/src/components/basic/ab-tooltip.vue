<script lang="ts" setup>
import { useMediaQuery } from '@vueuse/core';
import { NTooltip } from 'naive-ui';

// Unified NTooltip wrapper: delay, touch fallback (click trigger) and styles are
// defined only here.
const {
  content = '',
  placement = 'top',
  delay = 400,
} = defineProps<{
  content?: string;
  placement?:
    | 'top'
    | 'bottom'
    | 'left'
    | 'right'
    | 'top-start'
    | 'top-end'
    | 'bottom-start'
    | 'bottom-end';
  delay?: number;
}>();

// Touch devices can't hover: trigger on click instead
const isTouch = useMediaQuery('(hover: none) and (pointer: coarse)');
</script>

<template>
  <NTooltip
    :placement="placement"
    :delay="delay"
    :trigger="isTouch ? 'click' : 'hover'"
    :style="{ maxWidth: '360px', overflowWrap: 'anywhere' }"
  >
    <template #trigger>
      <slot />
    </template>
    <slot name="content">
      {{ content }}
    </slot>
  </NTooltip>
</template>

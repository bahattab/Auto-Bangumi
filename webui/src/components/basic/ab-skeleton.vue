<script lang="ts" setup>
// Skeleton screen (use skeletons for loading states, no spinners inside content).
// Presets mirror real layouts: lines (text) / row (list row) / card.
const { preset = 'lines', count = 3 } = defineProps<{
  preset?: 'lines' | 'row' | 'card';
  count?: number;
}>();

// Vary the line widths slightly so it doesn't look like neat placeholder boxes
const widths = ['62%', '88%', '40%', '75%', '55%'];
</script>

<template>
  <div class="ab-skeleton" aria-hidden="true">
    <template v-if="preset === 'lines'">
      <span
        v-for="i in count"
        :key="i"
        class="ab-skeleton-line"
        :style="{ width: widths[(i - 1) % widths.length] }"
      />
    </template>

    <template v-else-if="preset === 'row'">
      <span v-for="i in count" :key="i" class="ab-skeleton-row">
        <span class="ab-skeleton-line" style="width: 46%" />
        <span
          class="ab-skeleton-line ab-skeleton-line--dim"
          style="width: 68%"
        />
      </span>
    </template>

    <template v-else>
      <span v-for="i in count" :key="i" class="ab-skeleton-card" />
    </template>
  </div>
</template>

<style lang="scss" scoped>
.ab-skeleton {
  display: flex;
  flex-direction: column;
  gap: 9px;
  width: 100%;
}

@mixin shimmer {
  background: linear-gradient(
    90deg,
    var(--color-surface-2) 25%,
    var(--color-surface-hover) 45%,
    var(--color-surface-2) 65%
  );
  background-size: 240% 100%;
  animation: ab-skeleton-shimmer 1.4s ease-in-out infinite;

  @media (prefers-reduced-motion: reduce) {
    animation: none;
  }
}

.ab-skeleton-line {
  height: 13px;
  border-radius: var(--radius-sm);
  @include shimmer;

  &--dim {
    height: 11px;
    opacity: 0.7;
  }
}

.ab-skeleton-row {
  display: flex;
  flex-direction: column;
  gap: 7px;
  padding: 12px 14px;
  border-radius: var(--radius-md);
  background: var(--color-surface-2);

  .ab-skeleton-line {
    background: linear-gradient(
      90deg,
      var(--color-surface-hover) 25%,
      var(--color-surface) 45%,
      var(--color-surface-hover) 65%
    );
    background-size: 240% 100%;
    animation: ab-skeleton-shimmer 1.4s ease-in-out infinite;

    @media (prefers-reduced-motion: reduce) {
      animation: none;
    }
  }
}

.ab-skeleton-card {
  height: 120px;
  border-radius: var(--radius-md);
  @include shimmer;
}

@keyframes ab-skeleton-shimmer {
  from {
    background-position: 120% 0;
  }
  to {
    background-position: -120% 0;
  }
}
</style>

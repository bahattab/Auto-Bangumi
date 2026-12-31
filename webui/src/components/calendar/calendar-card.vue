<script lang="ts" setup>
import { ImageOff, Pin, X } from '@lucide/vue';
import type { BangumiGroup } from './types';

const { tr } = useTranslator();
const props = defineProps<{
  group: BangumiGroup;
  /** Whether to show the “unpin” button for manual pins (cards in the
      unknown-air-day section don't show it) */
  showUnpin?: boolean;
}>();

const emit = defineEmits<{
  (e: 'click'): void;
  (e: 'unpin', event: Event): void;
}>();

const posterSrc = computed(() =>
  resolvePosterUrl(props.group.primary.poster_link)
);
</script>

<template>
  <div class="calendar-card-wrapper">
    <div
      class="calendar-card"
      :class="{
        'calendar-card--pinned': showUnpin && group.primary.weekday_locked,
      }"
      role="button"
      tabindex="0"
      :aria-label="`Edit ${group.primary.official_title}`"
      @click="emit('click')"
      @keydown.enter="emit('click')"
      @keydown.space.prevent="emit('click')"
    >
      <div class="calendar-card-poster">
        <img
          v-if="group.primary.poster_link"
          :src="posterSrc"
          :alt="group.primary.official_title"
          class="calendar-card-img"
          loading="lazy"
        />
        <div v-else class="calendar-card-placeholder">
          <ImageOff :size="20" />
          <span class="calendar-card-placeholder-title">
            {{ tr(group.primary.official_title) }}
          </span>
        </div>
        <div class="calendar-card-overlay">
          <div class="calendar-card-overlay-title">
            {{ tr(group.primary.official_title) }}
          </div>
          <div class="calendar-card-overlay-tags">
            <ab-tag :title="`S${group.primary.season}`" type="info" />
            <ab-tag
              v-if="group.primary.group_name"
              :title="group.primary.group_name"
              type="info"
            />
          </div>
        </div>
        <!-- Pin indicator for manually assigned -->
        <div
          v-if="showUnpin && group.primary.weekday_locked"
          class="calendar-card-pin"
        >
          <Pin fill="currentColor" :size="12" />
        </div>
      </div>
    </div>
    <!-- Unpin button: covers the pin marker, shown on hover / keyboard focus -->
    <ab-icon-button
      v-if="showUnpin && group.primary.weekday_locked"
      class="calendar-unpin-btn"
      size="sm"
      round
      :label="$t('calendar.unpin')"
      @click="emit('unpin', $event)"
    >
      <X :size="12" />
    </ab-icon-button>
    <ab-badge
      v-if="group.rules.length > 1"
      class="group-badge"
      :count="group.rules.length"
    />
  </div>
</template>

<style lang="scss" scoped>
// Card wrapper for badge positioning
.calendar-card-wrapper {
  position: relative;
}

.group-badge {
  position: absolute;
  top: -6px;
  inset-inline-end: -6px;
  z-index: var(--z-dropdown);
  pointer-events: none;
}

.calendar-card {
  cursor: pointer;
  user-select: none;
  border-radius: var(--radius-sm);
  transition:
    transform var(--transition-fast),
    box-shadow var(--transition-fast);

  @media (hover: hover) {
    &:hover {
      transform: translateY(-2px);
      box-shadow: var(--shadow-md);
    }
  }

  &:focus-visible {
    outline: 2px solid var(--color-primary);
    outline-offset: 2px;
  }
}

.calendar-card-poster {
  position: relative;
  border-radius: var(--radius-sm);
  overflow: hidden;
  aspect-ratio: 2 / 3;
}

.calendar-card-img {
  width: 100%;
  height: 100%;
  object-fit: cover;
  display: block;
}

.calendar-card-placeholder {
  width: 100%;
  height: 100%;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 6px;
  padding: 8px;
  border-radius: inherit;
  background: var(--color-surface-2);
  box-shadow: inset 0 0 0 1px var(--color-border);
  color: var(--color-text-muted);
  transition: background-color var(--transition-normal);
}

// Without a poster, show the title directly on the card, otherwise it is just a gray
// placeholder block
.calendar-card-placeholder-title {
  font-size: 11px;
  font-weight: 500;
  line-height: 1.35;
  color: var(--color-text-secondary);
  text-align: center;
  overflow: hidden;
  overflow-wrap: anywhere;
  display: -webkit-box;
  -webkit-box-orient: vertical;
  -webkit-line-clamp: 4;
}

// Title and tags both sit at the bottom, leaving the top corners for the pin marker and
// group count badge
.calendar-card-overlay {
  position: absolute;
  inset: 0;
  display: flex;
  flex-direction: column;
  justify-content: flex-end;
  gap: 4px;
  padding: 5px;
  opacity: 0;
  background: rgba(0, 0, 0, 0.3);
  backdrop-filter: blur(2px);
  transition: opacity var(--transition-normal);

  @media (hover: hover) {
    .calendar-card:hover & {
      opacity: 1;
    }
  }
}

.calendar-card-overlay-title {
  padding: 0 1px;
  font-size: 11px;
  font-weight: 500;
  color: #fff;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  text-shadow: 0 1px 2px rgba(0, 0, 0, 0.5);
}

.calendar-card-overlay-tags {
  display: flex;
  gap: 3px;
  flex-wrap: wrap;

  :deep(.ab-tag) {
    background: var(--color-overlay);
    border-color: rgba(255, 255, 255, 0.4);
    color: var(--color-white);
    font-size: 9px;
    padding: 1px 5px;

    // Info chips on the poster overlay need no semantic color marker
    &::before {
      display: none;
    }
  }
}

// Pin indicator
.calendar-card-pin {
  position: absolute;
  top: 4px;
  inset-inline-start: 4px;
  width: 20px;
  height: 20px;
  border-radius: 50%;
  background: var(--color-primary);
  color: #fff;
  display: flex;
  align-items: center;
  justify-content: center;
  z-index: 2;
  box-shadow: 0 1px 3px rgba(0, 0, 0, 0.3);
}

// Unpin button: concentric with the pin marker, covers it on hover / focus
.calendar-unpin-btn {
  position: absolute;
  top: 1px;
  inset-inline-start: 1px;
  z-index: var(--z-dropdown);
  background: var(--color-surface);
  color: var(--color-text);
  box-shadow: var(--shadow-sm);
  opacity: 0;
  // Not clickable while invisible: touch has no hover, and tapping the card's top-left
  // corner must not silently unpin
  pointer-events: none;
  transition:
    opacity var(--transition-fast),
    background-color var(--transition-fast);

  // Keyboard focus only: after a tap opens the card, focus stays on it, which should
  // not keep the button visible
  .calendar-card-wrapper:has(:focus-visible) & {
    opacity: 1;
    pointer-events: auto;
  }

  @media (hover: hover) {
    .calendar-card-wrapper:hover & {
      opacity: 1;
      pointer-events: auto;
    }
  }
}

// Pinned card subtle styling: uses outline so the hover shadow doesn't cover it
.calendar-card--pinned {
  outline: 1.5px solid var(--color-primary);
}
</style>

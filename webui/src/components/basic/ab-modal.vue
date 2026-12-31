<script lang="ts" setup>
import { X } from '@lucide/vue';
import { NModal } from 'naive-ui';
import AbBottomSheet from './ab-bottom-sheet.vue';
import AbIconButton from './ab-icon-button.vue';
import { useBreakpointQuery } from '@/hooks/useBreakpointQuery';

// The single adaptive modal component (merges the old ab-popup / ab-adaptive-modal):
// centered dialog on desktop, bottom sheet on mobile. naive-ui NModal provides the
// focus trap and Esc/mask closing;
// without a preset it has no aria, so the dialog semantics are written on the panel.
const {
  title = '',
  size = 'md',
  closable = true,
  showClose = true,
  maxHeight = '85dvh',
  mobileFullscreen = false,
  avoidKeyboard = true,
} = defineProps<{
  title?: string;
  size?: 'sm' | 'md' | 'lg';
  /** When false, disables mask clicks and the close button (for modals that must not
      be interrupted mid-flow) */
  closable?: boolean;
  /** Hide the top-right X (confirm-style modals: Esc/mask can still close) */
  showClose?: boolean;
  maxHeight?: string;
  /** Use a full-screen sheet on mobile to hold long forms */
  mobileFullscreen?: boolean;
  /** Whether to shift the whole sheet up when the soft keyboard appears on mobile */
  avoidKeyboard?: boolean;
}>();

const emit = defineEmits<{ close: [] }>();

const show = defineModel<boolean>('show', { default: false });

const { isMobile } = useBreakpointQuery();
const titleId = useId();

function close() {
  if (!closable) return;
  show.value = false;
  emit('close');
}
</script>

<template>
  <!-- Mobile: bottom sheet -->
  <AbBottomSheet
    v-if="isMobile"
    :show="show"
    :title="title"
    :closeable="closable"
    :show-close="showClose"
    :close-label="$t('common.close')"
    :max-height="maxHeight"
    :fullscreen="mobileFullscreen"
    :avoid-keyboard="avoidKeyboard"
    @update:show="show = $event"
    @close="emit('close')"
  >
    <slot />
    <template v-if="$slots.footer" #footer>
      <slot name="footer" />
    </template>
  </AbBottomSheet>

  <!-- Desktop/tablet: centered dialog -->
  <NModal
    v-else
    :show="show"
    :mask-closable="closable"
    :close-on-esc="closable"
    @update:show="(value: boolean) => value || close()"
  >
    <div
      class="ab-modal-panel"
      :class="[
        `ab-modal-panel--${size}`,
        !$slots.default && 'ab-modal-panel--bare',
      ]"
      role="dialog"
      aria-modal="true"
      :aria-labelledby="title ? titleId : undefined"
    >
      <header v-if="title || (closable && showClose)" class="ab-modal-header">
        <h2 :id="titleId" class="ab-modal-title">
          {{ title }}
        </h2>
        <AbIconButton
          v-if="closable && showClose"
          class="ab-modal-close"
          size="sm"
          :label="$t('common.close')"
          @click="close"
        >
          <X :size="16" />
        </AbIconButton>
      </header>

      <div v-if="$slots.default" class="ab-modal-body" :style="{ maxHeight }">
        <slot />
      </div>

      <footer v-if="$slots.footer" class="ab-modal-footer">
        <slot name="footer" />
      </footer>
    </div>
  </NModal>
</template>

<style lang="scss" scoped>
.ab-modal-panel {
  display: flex;
  flex-direction: column;
  // The original wrapper's 16px margin; NModal's scroll container handles centering
  width: calc(100% - 32px);
  background: var(--color-surface);
  border-radius: var(--radius-md);
  box-shadow: var(--shadow-lg);
  overflow: hidden;

  &--sm {
    max-width: 400px;
  }

  &--md {
    max-width: 520px;
  }

  &--lg {
    max-width: 680px;
  }

  // Compact form without a body (confirm): no body between header and footer, so drop
  // the extra divider
  &--bare {
    .ab-modal-header {
      border-bottom: none;
      padding-bottom: 4px;
    }

    .ab-modal-footer {
      border-top: none;
      padding-top: 4px;
    }
  }
}

.ab-modal-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  padding: 13px 18px;
  border-bottom: 1px solid var(--color-border);
}

.ab-modal-title {
  margin: 0;
  font-size: 15px;
  font-weight: 650;
  color: var(--color-text);
}

.ab-modal-body {
  flex: 1;
  padding: 16px 18px;
  overflow-y: auto;
  font-size: 14px;
  color: var(--color-text);
}

.ab-modal-footer {
  display: flex;
  justify-content: flex-end;
  gap: 8px;
  padding: 12px 18px;
  border-top: 1px solid var(--color-border);
}
</style>

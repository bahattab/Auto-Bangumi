<script lang="ts">
import { computed, provide, ref, useId } from 'vue';
import type { ComputedRef, InjectionKey, Ref } from 'vue';

export interface AbFieldContext {
  /** id the native control should set (pairs with <label for>) */
  controlId: string;
  /** Controls that consume controlId set this true; only then is a real <label for>
      rendered */
  adopted: Ref<boolean>;
  /** id of the label text node (components that can't be linked with for use
      aria-labelledby) */
  labelId: string;
  /** List of description/error node ids; the control should set them as
      aria-describedby */
  describedBy: ComputedRef<string | undefined>;
  /** Whether currently in error state (the control should set aria-invalid and show
      error styling) */
  invalid: ComputedRef<boolean>;
}

export const abFieldInjectionKey: InjectionKey<AbFieldContext> =
  Symbol('ab-field');
</script>

<script lang="ts" setup>
// Form field container (replaces ab-label): label + description + error + aria wiring.
// The control goes in the default slot; ab-input etc. consume the injected id/aria
// context automatically.
const {
  description = '',
  error = '',
  required = false,
  label,
} = defineProps<{
  label: string | (() => string);
  description?: string;
  error?: string;
  required?: boolean;
}>();

// Vue types useId as nullable (outside a component instance); inside setup it is always
// a string
const controlId = useId() as string;
const labelId = useId() as string;
const descriptionId = useId() as string;
const errorId = useId() as string;

const labelText = computed(() =>
  typeof label === 'function' ? label() : label
);

const describedBy = computed(() => {
  const ids: string[] = [];
  if (description) ids.push(descriptionId);
  if (error) ids.push(errorId);
  return ids.length > 0 ? ids.join(' ') : undefined;
});

const invalid = computed(() => Boolean(error));

// Native controls such as ab-input claim controlId on mount; naive components can't
// take an id
// and use aria-labelledby (a span is rendered then instead of a dangling label[for])
const adopted = ref(false);

provide(abFieldInjectionKey, {
  controlId,
  adopted,
  labelId,
  describedBy,
  invalid,
});
</script>

<template>
  <div class="ab-field" :class="{ 'ab-field--invalid': invalid }">
    <div class="ab-field-main">
      <div class="ab-field-heading">
        <Component
          :is="adopted ? 'label' : 'span'"
          :id="labelId"
          class="ab-field-label"
          :for="adopted ? controlId : undefined"
        >
          {{ labelText }}
          <span v-if="required" class="ab-field-required" aria-hidden="true"
            >*</span
          >
        </Component>
        <p v-if="description" :id="descriptionId" class="ab-field-description">
          {{ description }}
        </p>
      </div>

      <div class="ab-field-control">
        <slot />
      </div>
    </div>

    <p v-if="error" :id="errorId" class="ab-field-error" role="alert">
      {{ error }}
    </p>
  </div>
</template>

<style lang="scss" scoped>
.ab-field {
  display: flex;
  flex-direction: column;
  gap: 5px;
  width: 100%;
}

.ab-field-main {
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  gap: 6px;
  min-height: 32px;

  @include forTablet {
    flex-direction: row;
    align-items: center;
    justify-content: space-between;
    gap: 12px;
  }
}

.ab-field-heading {
  display: flex;
  flex-direction: column;
  gap: 2px;
  min-width: 0;
}

.ab-field-label {
  font-size: 14px;
  color: var(--color-text);
  transition: color var(--transition-normal);
}

.ab-field-required {
  color: var(--color-danger);
}

.ab-field-description {
  margin: 0;
  font-size: 12.5px;
  color: var(--color-text-secondary);
  max-width: 46ch;
}

.ab-field-control {
  flex-shrink: 0;

  // On mobile the control takes the full row (keeps ab-label's behaviour)
  width: 100%;

  @include forTablet {
    width: auto;
  }

  // Keeps the control size convention of the old ab-label: dropdowns/inputs have a
  // 200px minimum width on desktop, so they don't shrink to just the arrow
  :deep(.n-select),
  :deep(.n-dynamic-tags),
  :deep(.ab-input) {
    width: 100%;

    @include forTablet {
      width: auto;
      min-width: 200px;
    }
  }

  :deep(.ab-input) {
    @include forTablet {
      width: 200px;
    }
  }
}

.ab-field-error {
  margin: 0;
  font-size: 12.5px;
  color: var(--color-danger);

  @include forTablet {
    text-align: end;
  }
}
</style>

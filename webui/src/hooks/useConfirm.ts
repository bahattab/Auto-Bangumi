import { reactive } from 'vue';

export interface ConfirmOptions {
  title: string;
  body?: string;
  confirmText?: string;
  cancelText?: string;
  /** Destructive action: the confirm button uses the danger variant */
  danger?: boolean;
}

interface ConfirmRequest extends ConfirmOptions {
  resolve: (value: boolean) => void;
}

// Module-level singleton state, consumed and rendered by ab-confirm-host (mounted in App.vue)
const state = reactive<{ current: ConfirmRequest | null }>({ current: null });

/**
 * Promise-style confirm dialog, replacing NPopconfirm / hand-rolled confirm modals:
 * `if (await confirm({ title, danger: true })) { … }`
 */
export function useConfirm() {
  function confirm(options: ConfirmOptions): Promise<boolean> {
    return new Promise<boolean>((resolve) => {
      // If a confirmation is already pending, cancel it first to avoid a dangling Promise
      state.current?.resolve(false);
      state.current = { ...options, resolve };
    });
  }

  return { confirm };
}

/** For internal use by ab-confirm-host only */
export function useConfirmState() {
  function settle(value: boolean) {
    state.current?.resolve(value);
    state.current = null;
  }

  return { state, settle };
}

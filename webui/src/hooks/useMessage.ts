import { createDiscreteApi } from 'naive-ui';
import type { GlobalThemeOverrides, MessageApi } from 'naive-ui';

// Soft Ink toast: an inverted ink bar. All types share one dark background; semantic color appears only on the icon.
// (Component-level tokens may use CSS variables; only `common` must be literals)
const toastTheme: GlobalThemeOverrides = {
  Message: {
    color: 'var(--color-text)',
    colorInfo: 'var(--color-text)',
    colorSuccess: 'var(--color-text)',
    colorError: 'var(--color-text)',
    colorWarning: 'var(--color-text)',
    colorLoading: 'var(--color-text)',
    textColor: 'var(--color-bg)',
    textColorInfo: 'var(--color-bg)',
    textColorSuccess: 'var(--color-bg)',
    textColorError: 'var(--color-bg)',
    textColorWarning: 'var(--color-bg)',
    textColorLoading: 'var(--color-bg)',
    iconColorInfo: 'var(--color-primary-light)',
    iconColorSuccess: 'var(--color-success)',
    iconColorError: 'var(--color-danger)',
    iconColorWarning: 'var(--color-warning)',
    borderRadius: 'var(--radius-md)',
    boxShadow: 'var(--shadow-md)',
  },
};

// Created at module load: if the first call happened inside the router guard's app.runWithContext(),
// the discrete app would look up n-message-provider from the outer app and fail (#1145).
const { message } = createDiscreteApi(['message'], {
  configProviderProps: { themeOverrides: toastTheme },
});

const TYPES = ['error', 'info', 'success', 'warning'] as const;

/** Backend texts have no Arabic version: the toast follows once translated. */
const translated = {
  ...message,
  ...Object.fromEntries(
    TYPES.map((type) => [
      type,
      (content: unknown, options?: object) => {
        const { tr } = useTranslator();
        if (typeof content !== 'string')
          return message[type](content as never, options);
        return message[type](() => tr(content), options);
      },
    ])
  ),
} as MessageApi;

export function useMessage() {
  return translated;
}

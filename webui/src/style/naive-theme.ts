import {
  unstableButtonRtl,
  unstableCheckboxRtl,
  unstableCollapseRtl,
  unstableCollapseTransitionRtl,
  unstableDataTableRtl,
  unstableDialogRtl,
  unstableDrawerRtl,
  unstableMessageRtl,
  unstablePopoverRtl,
  unstableScrollbarRtl,
  unstableSelectRtl,
  unstableTagRtl,
} from 'naive-ui';
import type { GlobalThemeOverrides } from 'naive-ui';

// naive-ui ab-* theme: the NConfigProvider at the root of App.vue picks it by light/dark mode.
// Button/Select/Switch tokens reference the app's own CSS custom properties
// directly (they resolve correctly under both `:root` and `.dark`), so they
// don't need to be duplicated between the light/dark override objects below.
// Note: color tokens in common go into naive-ui's (seemly) JS color math;
// a CSS variable there throws "[seemly/rgba]: Invalid color value var(...)" and crashes the whole
// page render (the Config page once went blank this way), so literals are required, one set per theme.
const primitiveOverrides: GlobalThemeOverrides = {
  Button: {
    borderRadiusTiny: 'var(--radius-sm)',
    borderRadiusSmall: 'var(--radius-sm)',
    borderRadiusMedium: 'var(--radius-sm)',
    borderRadiusLarge: 'var(--radius-md)',
  },
  Switch: {
    railColorActive: 'var(--color-primary)',
  },
  // Soft Ink: input controls are filled (surface-2) with no border;
  // border and outline appear only on focus (primary)
  Input: {
    color: 'var(--color-surface-2)',
    colorFocus: 'var(--color-surface)',
    border: '1px solid transparent',
    borderHover: '1px solid transparent',
    borderFocus: '1px solid var(--color-primary)',
    boxShadowFocus: '0 0 0 2px var(--color-primary-alpha)',
    borderRadius: 'var(--radius-sm)',
  },
  Select: {
    peers: {
      InternalSelection: {
        color: 'var(--color-surface-2)',
        colorActive: 'var(--color-surface)',
        border: '1px solid transparent',
        borderHover: '1px solid transparent',
        borderFocus: '1px solid var(--color-primary)',
        borderActive: '1px solid var(--color-primary)',
        boxShadowFocus: '0 0 0 2px var(--color-primary-alpha)',
        boxShadowActive: '0 0 0 2px var(--color-primary-alpha)',
        borderRadius: 'var(--radius-sm)',
      },
    },
  },
  Popover: {
    borderRadius: 'var(--radius-md)',
    boxShadow: 'var(--shadow-md)',
  },
  Dialog: {
    borderRadius: 'var(--radius-md)',
  },
  // Dropdown menus of ab-menu / ab-split-button
  Dropdown: {
    color: 'var(--color-surface)',
    borderRadius: 'var(--radius-md)',
    padding: '4px',
    fontSizeMedium: '13px',
    optionHeightMedium: '32px',
    optionTextColor: 'var(--color-text)',
    optionTextColorHover: 'var(--color-text)',
    optionColorHover: 'var(--color-surface-2)',
    prefixColor: 'var(--color-text)',
  },
  // ab-fold-panel: header/body spacing is managed by the component itself
  Collapse: {
    titlePadding: '0',
    itemMargin: '0',
    dividerColor: 'var(--color-border)',
    titleTextColor: 'var(--color-text-secondary)',
    titleFontSize: '15px',
    titleFontWeight: '600',
    textColor: 'var(--color-text)',
    fontSize: '14px',
  },
};

const lightOverrides: GlobalThemeOverrides = {
  ...primitiveOverrides,
  common: {
    errorColor: '#EF4444',
    errorColorHover: '#DC2626',
    errorColorPressed: '#B91C1C',
    errorColorSuppl: '#EF4444',
    primaryColor: '#6C4AB6',
    primaryColorHover: '#563A92',
    primaryColorPressed: '#4A3291',
    bodyColor: '#FAFAFA',
    cardColor: '#FFFFFF',
    borderColor: '#E2E8F0',
    textColorBase: '#1E293B',
    textColor1: '#1E293B',
    textColor2: '#64748B',
    textColor3: '#94A3B8',
  },
  Spin: {
    color: '#6C4AB6',
  },
  DataTable: {
    thColor: 'transparent',
    thColorHover: 'transparent',
    tdColorHover: 'var(--color-surface-hover)',
    borderColor: 'var(--color-border)',
  },
  Checkbox: {
    colorChecked: '#6C4AB6',
    borderFocus: '#6C4AB6',
    boxShadowFocus: '0 0 0 2px rgba(108, 74, 182, 0.2)',
    borderChecked: '1px solid #6C4AB6',
  },
};

const darkOverrides: GlobalThemeOverrides = {
  ...primitiveOverrides,
  common: {
    errorColor: '#F87171',
    errorColorHover: '#EF4444',
    errorColorPressed: '#DC2626',
    errorColorSuppl: '#F87171',
    primaryColor: '#8B6CC7',
    primaryColorHover: '#A78BDB',
    primaryColorPressed: '#7B5CB7',
    bodyColor: '#0F172A',
    cardColor: '#1E293B',
    borderColor: '#334155',
    textColorBase: '#F1F5F9',
    textColor1: '#F1F5F9',
    textColor2: '#94A3B8',
    textColor3: '#64748B',
  },
  Spin: {
    color: '#8B6CC7',
  },
  DataTable: {
    thColor: 'transparent',
    thColorHover: 'transparent',
    tdColorHover: 'var(--color-surface-hover)',
    borderColor: 'var(--color-border)',
  },
  Checkbox: {
    colorChecked: '#8B6CC7',
    borderFocus: '#8B6CC7',
    boxShadowFocus: '0 0 0 2px rgba(139, 108, 199, 0.2)',
    borderChecked: '1px solid #8B6CC7',
  },
};

export const abNaiveTheme = {
  light: lightOverrides,
  dark: darkOverrides,
};

/** Right-to-left styles of the naive-ui components in use (Arabic) */
export const abRtl = [
  unstableButtonRtl,
  unstableCheckboxRtl,
  unstableCollapseRtl,
  unstableCollapseTransitionRtl,
  unstableDataTableRtl,
  unstableDialogRtl,
  unstableDrawerRtl,
  unstableMessageRtl,
  unstablePopoverRtl,
  unstableScrollbarRtl,
  unstableSelectRtl,
  unstableTagRtl,
];

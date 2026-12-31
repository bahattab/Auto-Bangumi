import { createI18n } from 'vue-i18n';
import { createSharedComposable, useLocalStorage } from '@vueuse/core';
import enUS from '@/i18n/en.json';
import type { ApiSuccess } from '#/api';

export type Languages = 'en' | 'ar' | 'zh-CN';

function normalizeLocale(locale: string): Languages {
  if (locale.startsWith('zh')) return 'zh-CN';
  if (locale.startsWith('ar')) return 'ar';
  return 'en';
}

export const i18n = createI18n({
  legacy: false,
  locale: normalizeLocale(navigator.language),
  fallbackLocale: 'en',
  // Empty shells fix the locale type; loadLocale fills in the messages
  messages: { en: enUS, ar: {}, 'zh-CN': {} },
});

// The default language (en) is bundled; the others load on first use
const loaded = new Set<Languages>(['en']);

export async function loadLocale(locale: Languages) {
  if (loaded.has(locale)) return;
  const { default: msgs } =
    locale === 'ar'
      ? await import('@/i18n/ar.json')
      : await import('@/i18n/zh-CN.json');
  i18n.global.setLocaleMessage(locale, msgs);
  loaded.add(locale);
}

/** Set `lang` and the writing direction of the page. */
function applyDirection(locale: Languages) {
  document.documentElement.lang = locale;
  document.documentElement.dir = locale === 'ar' ? 'rtl' : 'ltr';
}

/** Preload the saved language before the first render, so English never flashes */
export function loadSavedLocale() {
  let saved: string | null = null;
  try {
    saved = localStorage.getItem('lang');
  } catch {
    // Reading can throw (private mode): fall back to the browser language
  }
  const locale = normalizeLocale(saved ?? navigator.language);
  applyDirection(locale);
  return loadLocale(locale);
}

export const useMyI18n = createSharedComposable(() => {
  const lang = useLocalStorage<Languages>(
    'lang',
    normalizeLocale(navigator.language)
  );

  i18n.global.locale.value = lang.value;

  // Load the messages first and keep the old language meanwhile
  watch(lang, async (val) => {
    await loadLocale(val);
    // The user may have switched again during a slow import: apply the latest
    if (lang.value !== val) return;
    i18n.global.locale.value = val;
    applyDirection(val);
  });

  const isRtl = computed(() => i18n.global.locale.value === 'ar');

  /** Backend and built-in texts exist in English and Chinese; Arabic is optional */
  function returnUserLangText(texts: {
    en: string;
    'zh-CN': string;
    ar?: string;
  }) {
    return texts[lang.value] ?? texts.en;
  }

  function returnUserLangMsg(res: ApiSuccess) {
    return returnUserLangText({ en: res.msg_en, 'zh-CN': res.msg_zh });
  }

  return {
    lang,
    i18n,
    t: i18n.global.t,
    locale: i18n.global.locale,
    isRtl,
    returnUserLangText,
    returnUserLangMsg,
  };
});

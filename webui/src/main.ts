import { createApp } from 'vue';
import { createPinia } from 'pinia';
import { router } from './router';
import { i18n, loadSavedLocale } from './hooks/useMyI18n';
import App from './App.vue';

import '@unocss/reset/tailwind-compat.css';
import 'virtual:uno.css';

const pinia = createPinia();

const app = createApp(App);
app.use(router);
app.use(pinia);
app.use(i18n);
// Render only after the saved language pack loads, to avoid a flash of English
// Mount even if loading fails, falling back to the default language
loadSavedLocale()
  .catch(() => {})
  .then(() => app.mount('#app'));

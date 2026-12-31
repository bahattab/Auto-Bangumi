<script setup lang="ts">
import { computed } from 'vue';
import {
  NConfigProvider,
  NDialogProvider,
  NMessageProvider,
  darkTheme,
} from 'naive-ui';
import { abNaiveTheme, abRtl } from './style/naive-theme';

const { isDark } = useDarkMode();
const { refresh, isLoggedIn } = useAuth();
const { isRtl } = useMyI18n();

if (isLoggedIn.value) {
  refresh();
}

const themeOverrides = computed(() =>
  isDark.value ? abNaiveTheme.dark : abNaiveTheme.light
);
const naiveTheme = computed(() => (isDark.value ? darkTheme : null));
</script>

<template>
  <Suspense>
    <NConfigProvider
      :theme="naiveTheme"
      :theme-overrides="themeOverrides"
      :rtl="isRtl ? abRtl : undefined"
    >
      <NMessageProvider>
        <NDialogProvider>
          <RouterView />
          <ab-confirm-host />
        </NDialogProvider>
      </NMessageProvider>
    </NConfigProvider>
  </Suspense>
</template>

<style lang="scss">
@use './style/var';
@use './style/transition';
@use './style/global';
</style>

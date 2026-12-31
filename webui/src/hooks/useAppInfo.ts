import { createSharedComposable, useIntervalFn } from '@vueuse/core';

export const useAppInfo = createSharedComposable(() => {
  const { isLoggedIn } = useAuth();
  const { connected: sseConnected, statusData } = useEventStream();
  const running = ref<boolean>(false);
  const version = ref<string>('');

  // Use pushed data while SSE is connected; otherwise fall back to polling.
  watch(statusData, (data) => {
    if (!data) return;
    running.value = data.status;
    version.value = data.version;
  });

  function getStatus() {
    // Skip this poll when SSE has taken over status pushes or the page is hidden.
    if (sseConnected.value || document.hidden) return;
    if (isLoggedIn.value) {
      apiProgram
        .status()
        .then((res) => {
          running.value = res.status;
          version.value = res.version;
        })
        .catch(() => {
          // Errors are already surfaced (throttled) by the axios interceptor;
          // swallow here so a transient backend restart doesn't spam an
          // unhandled rejection on every 3s poll tick.
        });
    }
  }

  const { pause: offUpdate, resume: onUpdate } = useIntervalFn(
    getStatus,
    3000,
    {
      immediate: false,
      immediateCallback: true,
    }
  );

  return {
    running,
    version,

    onUpdate,
    offUpdate,
  };
});

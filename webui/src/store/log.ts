import { useClipboard, useIntervalFn } from '@vueuse/core';

export const useLogStore = defineStore('log', () => {
  const message = useMessage();
  const { isLoggedIn } = useAuth();
  const { t } = useMyI18n();
  const { connected: sseConnected, logData } = useEventStream();

  const log = ref('');

  // Use pushed data while SSE is connected; otherwise fall back to polling.
  watch(logData, (data) => {
    if (data === null) return;
    log.value = data;
  });

  function getLog(force = false) {
    // Skip this poll when SSE has taken over log pushes or the page is hidden;
    // force = the user clicked refresh, always fetch (SSE only pushes on log changes,
    // so a new session may never receive the initial content).
    if (!force && (sseConnected.value || document.hidden)) return;
    if (isLoggedIn.value) {
      apiLog
        .getLog()
        .then((res) => {
          log.value = res;
        })
        .catch(() => {
          // Silent poll — keep the last log content on a transient failure.
        });
    }
  }

  const { execute: reset } = useApi(apiLog.clearLog, {
    showMessage: true,
    onSuccess() {
      log.value = '';
    },
  });

  const { pause: offUpdate, resume: onUpdate } = useIntervalFn(getLog, 10000, {
    immediate: false,
    immediateCallback: true,
  });

  watch(isLoggedIn, (loggedIn) => {
    if (!loggedIn) {
      offUpdate();
    }
  });

  const { copy: clipboardCopy, isSupported: clipboardSupported } = useClipboard(
    {
      legacy: true,
    }
  );

  function copy() {
    if (clipboardSupported.value) {
      clipboardCopy(log.value);
      message.success(t('notify.copy_success'));
    } else {
      message.error(t('notify.copy_failed'));
    }
  }

  return {
    log,
    getLog,
    reset,
    onUpdate,
    offUpdate,
    copy,
  };
});

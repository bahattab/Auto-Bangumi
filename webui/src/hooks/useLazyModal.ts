import type { Component, Ref } from 'vue';

/**
 * Load and mount the modal only when first opened.
 * Render once `comp` is ready, and set `shown` to true on the tick after mounting
 * so that NModal's enter transition (appear) still works.
 */
export function useLazyModal(
  open: Ref<boolean>,
  load: () => Promise<{ default: Component }>
) {
  const comp = shallowRef<Component>();
  const shown = ref(false);

  watch(
    open,
    async (val) => {
      if (val && !comp.value) {
        try {
          comp.value = (await load()).default;
        } catch {
          // Old chunks 404 after an upgrade: reload the page once for the new entry; a sessionStorage flag prevents reload loops
          try {
            if (!sessionStorage.getItem('lazy-modal-reload')) {
              sessionStorage.setItem('lazy-modal-reload', '1');
              location.reload();
            }
          } catch {
            // Do not reload when sessionStorage is unavailable, to avoid an infinite loop
          }
          return;
        }
        await nextTick();
      }
      shown.value = open.value;
    },
    { immediate: true }
  );

  return { comp, shown };
}

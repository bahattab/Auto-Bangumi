import { useIntervalFn } from '@vueuse/core';
import type { InboxMessage } from '@/api/notification';
import { idLabel } from '@/utils/id-label';

/** Message kinds that have i18n text; unknown kinds fall back to the backend's stored title/body. */
const KNOWN_KINDS = [
  'rss_failure',
  'download_failure',
  'offset_review',
  'downloader_unavailable',
  'update_available',
  'update_applied',
  'update_failed',
  'llm_auth_failure',
  'llm_plugin_install_failed',
  'rename_conflict',
  'rename_skipped',
] as const;

export const useNotificationStore = defineStore('notification', () => {
  const message = useMessage();
  const { t } = useMyI18n();
  const { tr } = useTranslator();
  const { isLoggedIn } = useAuth();
  const { connected: sseConnected, notificationData } = useEventStream();

  const messages = ref<InboxMessage[]>([]);
  const total = ref(0);
  const unreadCount = ref(0);
  const isLoading = ref(false);
  const panelOpen = ref(false);
  // null = no first frame yet; the first frame only syncs the unread count, no toasts for the backlog
  let lastLatestId: number | null = null;

  function titleOf(msg: InboxMessage): string {
    if (!(KNOWN_KINDS as readonly string[]).includes(msg.kind)) {
      return tr(msg.title);
    }
    return t(`notifications.kind.${msg.kind}.title`);
  }

  function bodyOf(msg: InboxMessage): string {
    if (!(KNOWN_KINDS as readonly string[]).includes(msg.kind)) {
      return tr(msg.body);
    }
    // Translate the external values; the sentence around them is localized
    const payload: Record<string, unknown> = { ...msg.payload };
    for (const key of ['official_title', 'error', 'reason', 'message']) {
      if (
        msg.kind !== 'downloader_unavailable' &&
        typeof payload[key] === 'string'
      )
        payload[key] = tr(payload[key]);
    }
    if (typeof payload.torrent_name === 'string')
      payload.torrent_name = tr(payload.torrent_name, true);
    if (msg.kind === 'downloader_unavailable') {
      const reason = String(payload.reason || 'unreachable');
      return `${payload.host ?? ''}: ${t(`notifications.reason.${reason}`)}`;
    }
    if (msg.kind === 'rename_skipped') {
      // Show the renaming method's display name, not the internal id; plugin custom methods fall back to the id
      const strategy = idLabel(
        t,
        'config.manage_set.strategy_labels',
        String(payload.strategy ?? '')
      );
      return t(`notifications.kind.${msg.kind}.body`, { ...payload, strategy });
    }
    return t(`notifications.kind.${msg.kind}.body`, payload);
  }

  async function fetchMessages() {
    if (!isLoggedIn.value) return;
    isLoading.value = true;
    try {
      const res = await apiNotification.getMessages({ limit: 50 });
      messages.value = res.messages;
      total.value = res.total;
      unreadCount.value = res.unread_count;
    } catch {
      // Keep old data if the background refresh fails
    } finally {
      isLoading.value = false;
    }
  }

  // SSE frame: sync unread count; a larger latest_id means new messages → refresh the list and toast
  // new error-level messages (skip the first frame after login to avoid spamming the backlog).
  watch(notificationData, (frame) => {
    if (!frame) return;
    unreadCount.value = frame.unread_count;
    const isFirstFrame = lastLatestId === null;
    const hasNew = !isFirstFrame && frame.latest_id > (lastLatestId as number);
    lastLatestId = frame.latest_id;
    if (hasNew) {
      fetchMessages().then(() => {
        const head = messages.value[0];
        if (head && !head.read && head.severity === 'error') {
          message.error(titleOf(head));
        }
      });
    } else if (panelOpen.value && !isFirstFrame) {
      // Keep an open panel in sync with read/delete actions from other clients
      fetchMessages();
    }
  });

  // Fallback while SSE is disconnected: poll the unread count every 30s (silently).
  async function pollUnread() {
    if (sseConnected.value || document.hidden || !isLoggedIn.value) return;
    try {
      unreadCount.value = await apiNotification.getUnreadCount();
    } catch {
      // Silent poll — keep the last count on a transient failure.
    }
  }

  const { pause: offPoll, resume: onPoll } = useIntervalFn(pollUnread, 30000, {
    immediate: false,
    immediateCallback: true,
  });

  watch(
    isLoggedIn,
    (loggedIn) => {
      if (loggedIn) {
        onPoll();
      } else {
        offPoll();
        messages.value = [];
        total.value = 0;
        unreadCount.value = 0;
        lastLatestId = null;
      }
    },
    { immediate: true }
  );

  async function markRead(id: number) {
    const target = messages.value.find((m) => m.id === id);
    if (!target || target.read) return;
    try {
      await apiNotification.markRead(id);
      target.read = true;
      unreadCount.value = Math.max(0, unreadCount.value - 1);
    } catch {
      // On failure keep the state; the next SSE frame corrects it
    }
  }

  async function markAllRead() {
    try {
      await apiNotification.markAllRead();
      messages.value.forEach((m) => {
        m.read = true;
      });
      unreadCount.value = 0;
    } catch {
      // Same as above
    }
  }

  async function remove(id: number) {
    try {
      await apiNotification.removeMessage(id);
      const target = messages.value.find((m) => m.id === id);
      messages.value = messages.value.filter((m) => m.id !== id);
      total.value = Math.max(0, total.value - 1);
      if (target && !target.read) {
        unreadCount.value = Math.max(0, unreadCount.value - 1);
      }
    } catch {
      // Same as above
    }
  }

  async function clearAll() {
    try {
      await apiNotification.clearAll();
      messages.value = [];
      total.value = 0;
      unreadCount.value = 0;
    } catch {
      // Same as above
    }
  }

  return {
    messages,
    total,
    unreadCount,
    isLoading,
    panelOpen,
    fetchMessages,
    markRead,
    markAllRead,
    remove,
    clearAll,
    titleOf,
    bodyOf,
  };
});

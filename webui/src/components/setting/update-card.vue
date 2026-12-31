<script lang="ts" setup>
import { NProgress, NSpin } from 'naive-ui';
import { useConfirm } from '@/hooks/useConfirm';
import { renderMarkdown } from '@/utils/markdown';
import type { UpdateChannel, UpdateInfo } from '#/update';

const { trMarkdown } = useTranslator();
const { t } = useMyI18n();
const { confirm } = useConfirm();

async function onApplyClick() {
  const ok = await confirm({
    title: t('update.confirm_title'),
    body: t('update.confirm_body'),
    confirmText: t('update.update_now'),
  });
  if (ok) onApply();
}

async function onRollbackClick() {
  const ok = await confirm({
    title: t('update.rollback'),
    body: t('update.rollback_confirm'),
    confirmText: t('update.rollback'),
    danger: true,
  });
  if (ok) onRollback();
}
const message = useMessage();
const { updateData } = useEventStream();
const { version } = useAppInfo();
const configStore = useConfigStore();
const { getConfig } = configStore;
const { config, isDirty } = storeToRefs(configStore);

const info = ref<UpdateInfo | null>(null);
const channel = ref<UpdateChannel>(config.value.update?.channel ?? 'stable');
const autoCheck = ref(true);

// Channel / auto-check changes are written straight back to config (bypassing the
// settings page's “save and restart” flow,
// and triggering no restart). With unsaved changes on the settings page, only the
// in-memory value changes and is submitted with the user's save.
async function persistUpdateSetting(patch: {
  channel?: UpdateChannel;
  auto_check?: boolean;
}) {
  const hasPendingEdits = isDirty.value;
  if (!hasPendingEdits) await getConfig();
  config.value.update = { ...config.value.update, ...patch };
  if (!hasPendingEdits) {
    await apiConfig.updateConfig(JSON.parse(JSON.stringify(config.value)));
    await getConfig();
  }
}

function onChannelToggle(beta: boolean) {
  channel.value = beta ? 'beta' : 'stable';
  persistUpdateSetting({ channel: channel.value });
}

function onAutoCheckToggle(value: boolean) {
  autoCheck.value = value;
  persistUpdateSetting({ auto_check: value });
}
const checking = ref(false);
const applying = ref(false);
const restarting = ref(false);
const restartTimedOut = ref(false);

let pollTimer: ReturnType<typeof setInterval> | undefined;
let timeoutTimer: ReturnType<typeof setTimeout> | undefined;

const currentVersion = computed(
  () => info.value?.current || version.value || '-'
);
const hasUpdate = computed(() => info.value?.has_update === true);
const canRollback = computed(() => info.value?.can_rollback === true);
const appliedVersion = computed(() => info.value?.applied_version || '');

// SSE-pushed progress: drives the progress bar and stage text during apply.
const progress = computed(() => updateData.value);
const progressPercent = computed(() => progress.value?.percent ?? 0);
const isDownloading = computed(() => progress.value?.phase === 'downloading');

const phaseLabel = computed(() => {
  const phase = progress.value?.phase;
  const map: Record<string, string> = {
    downloading: t('update.phase_downloading'),
    verifying: t('update.phase_verifying'),
    unpacking: t('update.phase_unpacking'),
    promoting: t('update.phase_promoting'),
  };
  return phase ? (map[phase] ?? '') : '';
});

// Same safe renderer as the plugin README: escape all HTML first; links accept only
// http(s)
const notesHtml = computed(() =>
  renderMarkdown(trMarkdown(info.value?.notes ?? ''))
);

// Time the last check finished; refreshed on every user-initiated check, as feedback
// that "it really did check".
const lastCheckedAt = ref<Date | null>(null);
const lastCheckedLabel = computed(() =>
  lastCheckedAt.value ? lastCheckedAt.value.toLocaleTimeString() : ''
);

// userInitiated: from the “check for updates” button. Forces past the backend's
// 15-minute cache and shows active feedback;
// the automatic check on mount uses the cache and stays quiet.
async function onCheck(userInitiated = false) {
  checking.value = true;
  try {
    const res = await apiUpdate.check(channel.value, userInitiated);
    info.value = res;
    lastCheckedAt.value = new Date();
    if (res.error) {
      // Show the backend's specific reason (e.g. GitHub rate limit / no matching
      // Release) instead of generic text
      message.error(`${t('update.check_failed')}: ${res.error}`);
    } else if (userInitiated) {
      if (res.has_update) {
        message.info(t('update.found_new', { version: res.latest ?? '' }));
      } else {
        message.success(t('update.up_to_date'));
      }
    }
  } catch {
    // The axios interceptor has already reported the network error
  } finally {
    checking.value = false;
  }
}

function startRestartWatch() {
  restarting.value = true;
  restartTimedOut.value = false;
  let sawDown = false;
  clearInterval(pollTimer);
  pollTimer = setInterval(async () => {
    try {
      await apiProgram.status();
      // Restart done: only after first being unreachable (sawDown) and then recovering
      // is it considered back.
      if (sawDown) {
        clearInterval(pollTimer);
        clearTimeout(timeoutTimer);
        window.location.reload();
      }
    } catch {
      sawDown = true;
    }
  }, 3000);
  // Still not recovered after the timeout: hint that restart: unless-stopped or a
  // manual restart is needed.
  clearTimeout(timeoutTimer);
  timeoutTimer = setTimeout(() => {
    restartTimedOut.value = true;
  }, 60000);
}

async function onApply() {
  applying.value = true;
  try {
    const res = await apiUpdate.apply(channel.value);
    if (res.success && res.restart_required) {
      startRestartWatch();
    } else {
      message.error(res.message || t('update.failed'));
      applying.value = false;
    }
  } catch {
    applying.value = false;
  }
}

async function onRollback() {
  applying.value = true;
  try {
    const res = await apiUpdate.rollback();
    if (res.success && res.restart_required) {
      startRestartWatch();
    } else {
      message.error(res.message || t('update.failed'));
      applying.value = false;
    }
  } catch {
    applying.value = false;
  }
}

// After switching channel, if a check was already done, re-check with the new channel
// automatically.
watch(channel, () => {
  if (info.value) onCheck();
});

onMounted(async () => {
  // The log page may not have loaded config yet: fetch it first to avoid reading the
  // initConfig defaults
  if (!isDirty.value) {
    try {
      await getConfig();
    } catch {
      // Handle a fetch failure with the default behaviour
    }
  }
  channel.value = config.value.update?.channel ?? 'stable';
  autoCheck.value = config.value.update?.auto_check !== false;
  if (autoCheck.value) {
    onCheck();
  }
});

onBeforeUnmount(() => {
  clearInterval(pollTimer);
  clearTimeout(timeoutTimer);
});
</script>

<template>
  <ab-fold-panel :title="$t('update.title')">
    <div class="update-card">
      <!-- Version info -->
      <div class="update-row">
        <span class="update-key">{{ $t('update.current_version') }}</span>
        <span class="update-val">{{ currentVersion }}</span>
      </div>
      <div v-if="info?.latest" class="update-row">
        <span class="update-key">{{ $t('update.latest_version') }}</span>
        <span class="update-val">
          {{ info.latest }}
          <ab-tag
            v-if="hasUpdate"
            type="success"
            :title="$t('update.update_available')"
          />
        </span>
      </div>

      <p v-if="appliedVersion" class="update-hint">
        {{ $t('update.applied_overlay', { version: appliedVersion }) }}
      </p>

      <!-- Channel selection -->
      <div class="update-row">
        <span class="update-key">{{ $t('update.channel') }}</span>
        <div class="update-channel">
          <span :class="{ dim: channel === 'beta' }">
            {{ $t('update.channel_stable') }}
          </span>
          <ab-switch
            :model-value="channel === 'beta'"
            :disabled="applying || restarting"
            :aria-label="$t('update.channel')"
            @update:model-value="onChannelToggle"
          />
          <span :class="{ dim: channel === 'stable' }">
            {{ $t('update.channel_beta') }}
          </span>
        </div>
      </div>

      <!-- Auto check -->
      <div class="update-row">
        <span class="update-key">{{ $t('update.auto_check') }}</span>
        <ab-switch
          :model-value="autoCheck"
          :disabled="applying || restarting"
          :aria-label="$t('update.auto_check')"
          @update:model-value="onAutoCheckToggle"
        />
      </div>

      <!-- Status hints -->
      <p v-if="info && !info.error && !hasUpdate" class="update-ok">
        {{ $t('update.up_to_date') }}
      </p>

      <!-- Release notes -->
      <div v-if="hasUpdate && notesHtml" class="update-notes-wrap">
        <div class="update-key">
          {{ $t('update.release_notes') }}
        </div>
        <!-- renderMarkdown escapes all HTML first and emits only whitelisted tags
             and http(s) links -->
        <div class="update-notes" v-html="notesHtml" />
      </div>

      <!-- Progress bar (during apply) -->
      <div v-if="applying && progress && !restarting" class="update-progress">
        <NProgress
          type="line"
          :percentage="isDownloading ? progressPercent : 100"
          :processing="!isDownloading"
          :indicator-placement="isDownloading ? 'outside' : 'inside'"
        />
        <div class="update-phase">
          {{ phaseLabel || progress.message }}
        </div>
      </div>

      <!-- Restarting -->
      <div v-if="restarting" class="update-restart">
        <NSpin size="small" />
        <span>{{ $t('update.restarting') }}</span>
      </div>
      <p v-if="restartTimedOut" class="update-warn">
        {{ $t('update.restart_timeout') }}
      </p>

      <!-- Last check time: gives "check for updates" a visible state change -->
      <p v-if="lastCheckedLabel" class="update-checked">
        {{ $t('update.last_checked', { time: lastCheckedLabel }) }}
      </p>

      <!-- Note that restart: unless-stopped is required -->
      <p class="update-note">
        {{ $t('update.restart_note') }}
      </p>

      <!-- Action buttons -->
      <div class="update-actions">
        <ab-button
          size="sm"
          variant="secondary"
          :loading="checking"
          :disabled="applying || restarting"
          @click="onCheck(true)"
        >
          {{ checking ? $t('update.checking') : $t('update.check') }}
        </ab-button>

        <ab-button
          variant="primary"
          size="sm"
          :disabled="!hasUpdate || applying || restarting"
          @click="onApplyClick"
        >
          {{ $t('update.update_now') }}
        </ab-button>

        <ab-button
          v-if="canRollback"
          variant="danger"
          size="sm"
          :disabled="applying || restarting"
          @click="onRollbackClick"
        >
          {{ $t('update.rollback') }}
        </ab-button>
      </div>
    </div>
  </ab-fold-panel>
</template>

<style lang="scss" scoped>
.update-card {
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.update-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
}

.update-key {
  font-size: 14px;
  color: var(--color-text);
}

.update-val {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 14px;
  font-family: var(--font-mono);
  font-variant-numeric: tabular-nums;
  color: var(--color-text);

  // Labels are text; no monospace
  .ab-tag {
    font-family: var(--font-family);
  }
}

.update-channel {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 13px;

  .dim {
    color: var(--color-text-muted);
  }
}

.update-hint,
.update-ok,
.update-note,
.update-warn,
.update-checked {
  font-size: 12px;
  margin: 0;
}

.update-checked {
  color: var(--color-text-muted);
}

.update-hint {
  color: var(--color-primary);
}

.update-ok {
  color: var(--color-text-secondary);
}

.update-note {
  color: var(--color-text-muted);
}

.update-warn {
  color: var(--color-warning);
}

.update-notes-wrap {
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.update-notes {
  max-height: 200px;
  overflow: auto;
  padding: 8px 10px;
  border-radius: var(--radius-sm);
  border: 1px solid var(--color-border);
  font-size: 12px;
  line-height: 1.6;
  color: var(--color-text-secondary);
  word-break: break-word;

  :deep(:is(p, ul, ol, h3, h4, h5, h6)) {
    margin: 0 0 4px;
  }

  :deep(:is(h3, h4, h5, h6)) {
    font-size: 12px;
    font-weight: 600;
    color: var(--color-text);
  }

  :deep(ul) {
    padding-inline-start: 18px;
    list-style: disc;
  }

  :deep(ol) {
    padding-inline-start: 18px;
    list-style: decimal;
  }

  :deep(code) {
    padding: 1px 4px;
    border-radius: 3px;
    background: var(--color-border);
    font-family: var(--font-mono);
    font-size: 11px;
  }

  :deep(pre) {
    margin: 4px 0;
    padding: 8px;
    border-radius: var(--radius-sm);
    background: var(--color-surface-2);
    overflow-x: auto;

    code {
      padding: 0;
      background: none;
    }
  }
}

.update-progress {
  display: flex;
  flex-direction: column;
  gap: 4px;
}

.update-phase {
  font-size: 12px;
  color: var(--color-text-muted);
}

.update-restart {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 13px;
  color: var(--color-primary);
}

.update-actions {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  margin-top: 4px;
}

.update-confirm {
  max-width: 260px;
  display: flex;
  flex-direction: column;
  gap: 4px;
  font-size: 13px;
}
</style>

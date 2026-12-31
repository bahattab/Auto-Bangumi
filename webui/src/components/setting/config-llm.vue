<script lang="ts" setup>
import { NSelect } from 'naive-ui';
import type { SelectGroupOption, SelectOption } from 'naive-ui';
import type { LLMProviderView } from '@/api/llm';
import type { SelectItem } from '#/components';

const { t } = useMyI18n();
const message = useMessage();
const { getSettingGroup } = useConfigStore();

const llm = getSettingGroup('llm');

// --- Provider list (built-in / installed / downloadable) ---------------------
const providerList = ref<LLMProviderView[]>([]);
// Anything already in /config/llm/providers counts as "available"; anything not listed
// = downloadable plugin
const KNOWN_DOWNLOADABLE: { id: string; display_name: string }[] = [
  { id: 'github-copilot', display_name: 'GitHub Copilot' },
  { id: 'codex-chatgpt', display_name: 'ChatGPT (Codex)' },
];
const busyProvider = ref('');
const providersLoaded = ref(false);

async function loadProviders() {
  try {
    providerList.value = await apiLLM.getProviders();
  } catch {
    providerList.value = [];
  } finally {
    providersLoaded.value = true;
  }
}
onMounted(loadProviders);

const selected = computed(() =>
  providerList.value.find((p) => p.id === llm.value.provider)
);
const isSubscription = computed(
  () =>
    selected.value?.auth_kind === 'oauth' ||
    selected.value?.auth_kind === 'device_code'
);
// Downloadable = list loaded, not in the list, and a known downloadable plugin.
const isDownloadable = computed(
  () =>
    providersLoaded.value &&
    !selected.value &&
    KNOWN_DOWNLOADABLE.some((p) => p.id === llm.value.provider)
);
// API-Key form: the selection is of the api_key kind, or a safe fallback when the list
// isn't loaded / failed to load
// (so built-in openai isn't wrongly shown as "not installed / install").
const isBuiltinLike = computed(
  () =>
    selected.value?.auth_kind === 'api_key' ||
    (!selected.value && !isDownloadable.value && !isSubscription.value)
);

const providerOptions = computed<SelectGroupOption[]>(() => {
  const builtin = providerList.value.filter((p) => p.builtin);
  const installed = providerList.value.filter(
    (p) => !p.builtin && p.auth_kind === 'api_key'
  );
  const subscription = providerList.value.filter(
    (p) => !p.builtin && p.auth_kind !== 'api_key'
  );
  const installedIds = new Set(providerList.value.map((p) => p.id));
  const downloadable = KNOWN_DOWNLOADABLE.filter(
    (p) => !installedIds.has(p.id)
  );
  const groups: SelectGroupOption[] = [];
  const toOpt = (p: { id: string; display_name: string }) => ({
    label: p.display_name,
    value: p.id,
  });
  if (builtin.length)
    groups.push({
      type: 'group',
      label: t('config.llm_set.group_builtin'),
      key: 'builtin',
      children: builtin.map(toOpt),
    });
  if (installed.length)
    groups.push({
      type: 'group',
      label: t('config.llm_set.group_installed'),
      key: 'installed',
      children: installed.map(toOpt),
    });
  if (subscription.length)
    groups.push({
      type: 'group',
      label: t('config.llm_set.group_subscription'),
      key: 'subscription',
      children: subscription.map(toOpt),
    });
  if (downloadable.length)
    groups.push({
      type: 'group',
      label: t('config.llm_set.group_available'),
      key: 'available',
      children: downloadable.map(toOpt),
    });
  return groups;
});

// --- Read/write credentials/model/endpoint per provider: built-ins use flat fields,
// others providers[id] ---
function fieldGet(field: 'api_key' | 'model' | 'base_url'): string {
  const pid = llm.value.provider;
  const builtin = selected.value?.builtin ?? pid === 'openai';
  if (builtin) return llm.value[field];
  return llm.value.providers?.[pid]?.[field] ?? '';
}
function fieldSet(field: 'api_key' | 'model' | 'base_url', value: string) {
  const pid = llm.value.provider;
  const builtin = selected.value?.builtin ?? pid === 'openai';
  if (builtin) {
    llm.value[field] = value;
    return;
  }
  if (!llm.value.providers) llm.value.providers = {};
  if (!llm.value.providers[pid])
    llm.value.providers[pid] = { api_key: '', model: '', base_url: '' };
  llm.value.providers[pid][field] = value;
}
const apiKey = computed({
  get: () => fieldGet('api_key'),
  set: (v: string) => fieldSet('api_key', v),
});
const model = computed({
  get: () => fieldGet('model'),
  set: (v: string) => fieldSet('model', v),
});
const baseUrl = computed({
  get: () => fieldGet('base_url'),
  set: (v: string) => fieldSet('base_url', v),
});

// Parse mode options need localized labels; computed keeps them in sync on language
// change
const modeItems = computed<SelectItem[]>(() => [
  { id: 1, label: t('config.llm_set.mode_fallback'), value: 'fallback' },
  { id: 2, label: t('config.llm_set.mode_primary'), value: 'primary' },
]);

const modelPlaceholder = computed(
  () => selected.value?.default_model || 'gpt-6.1-terra'
);
const baseUrlPlaceholder = computed(
  () => selected.value?.preset_base_url || 'https://api.openai.com/v1'
);

// --- Install / uninstall / authenticate ----------------------------------------
const showAuthDialog = ref(false);
const confirmRisk = ref(false);
const pendingInstallId = ref('');

// Copilot/Codex are a ToS gray area: show a risk confirmation before installing
function needsRiskNotice(id: string): boolean {
  return id === 'github-copilot' || id === 'codex-chatgpt';
}

async function onInstall(id: string) {
  if (needsRiskNotice(id) && !confirmRisk.value) {
    pendingInstallId.value = id;
    confirmRisk.value = true;
    return;
  }
  confirmRisk.value = false;
  busyProvider.value = id;
  try {
    await apiLLM.installProvider(id);
    await loadProviders();
    message.success(t('config.llm_set.install_success'));
  } catch {
    // Failure details are presented by the notification center
    message.error(t('config.llm_set.install_failed'));
  } finally {
    busyProvider.value = '';
  }
}

async function onUninstall(id: string) {
  busyProvider.value = id;
  try {
    await apiLLM.uninstallProvider(id);
    await loadProviders();
  } catch {
    message.error(t('config.llm_set.install_failed'));
  } finally {
    busyProvider.value = '';
  }
}

async function onDisconnect(id: string) {
  await apiLLM.disconnect(id);
  await loadProviders();
}

function onAuthConnected() {
  loadProviders();
}

// --- Fetch the model list on demand (api_key kind) -----------------------------
const modelOptions = ref<SelectOption[]>([]);
const modelsLoading = ref(false);
let fetchedFor = '';

function credentialsKey(): string {
  return [llm.value.provider, apiKey.value, baseUrl.value].join('|');
}

async function fetchModels() {
  if (modelsLoading.value || fetchedFor === credentialsKey()) return;
  modelsLoading.value = true;
  try {
    const models = await apiConfig.getLLMModels({
      provider: llm.value.provider,
      api_key: apiKey.value,
      base_url: baseUrl.value,
    });
    modelOptions.value = models.map((m) => ({ label: m, value: m }));
    fetchedFor = credentialsKey();
  } catch {
    message.error(t('config.llm_set.models_failed'));
  } finally {
    modelsLoading.value = false;
  }
}

function onModelDropdownShow(show: boolean) {
  if (show) fetchModels();
}

watch(
  () => llm.value.provider,
  () => {
    modelOptions.value = [];
    fetchedFor = '';
  }
);

const showTuning = ref(false);

// Timeout/cache/concurrency/circuit-breaker tuning items, tucked into the advanced fold
const tuningItems = computed(() => [
  { key: 'timeout' as const, label: t('config.llm_set.timeout') },
  { key: 'cache_ttl' as const, label: t('config.llm_set.cache_ttl') },
  {
    key: 'max_concurrency' as const,
    label: t('config.llm_set.max_concurrency'),
  },
  {
    key: 'failure_threshold' as const,
    label: t('config.llm_set.failure_threshold'),
  },
  {
    key: 'failure_backoff' as const,
    label: t('config.llm_set.failure_backoff'),
  },
]);
</script>

<template>
  <ab-fold-panel :title="$t('config.llm_set.title')">
    <div class="llm-section">
      <ab-alert>{{ $t('config.llm_set.hint') }}</ab-alert>

      <ab-setting
        v-model:data="llm.enable"
        :label="() => t('config.llm_set.enable')"
        type="switch"
      />

      <div v-if="llm.enable" class="llm-config">
        <ab-field :label="() => t('config.llm_set.provider')">
          <NSelect
            v-model:value="llm.provider"
            class="model-select"
            :options="providerOptions"
            :aria-label="t('config.llm_set.provider')"
          />
        </ab-field>

        <ab-setting
          v-model:data="llm.mode"
          :label="() => t('config.llm_set.mode')"
          type="select"
          :prop="{ items: modeItems }"
        />

        <!-- Subscription providers: connection status chip or Connect button -->
        <div v-if="isSubscription" class="llm-subscription">
          <div v-if="selected?.connected" class="llm-connected">
            <ab-status
              state="running"
              :label="
                t('config.llm_set.connected_as', {
                  account: selected.account_label || selected.display_name,
                })
              "
            />
            <ab-button
              size="sm"
              variant="ghost"
              @click="onDisconnect(selected.id)"
            >
              {{ t('config.llm_set.disconnect') }}
            </ab-button>
          </div>
          <ab-button
            v-else
            variant="primary"
            size="sm"
            @click="showAuthDialog = true"
          >
            {{ t('config.llm_set.connect') }}
          </ab-button>
        </div>

        <!-- api_key kind (built-in + presets): key + model + base_url -->
        <template v-if="isBuiltinLike">
          <ab-setting
            v-model:data="apiKey"
            :label="() => t('config.llm_set.api_key')"
            type="input"
            :prop="{ type: 'password', placeholder: 'sk-...' }"
          />

          <ab-field :label="() => t('config.llm_set.model')">
            <NSelect
              v-model:value="model"
              class="model-select"
              filterable
              tag
              :options="modelOptions"
              :loading="modelsLoading"
              :placeholder="modelPlaceholder"
              :aria-label="t('config.llm_set.model')"
              @update:show="onModelDropdownShow"
            />
          </ab-field>

          <ab-setting
            v-if="selected?.needs_base_url"
            v-model:data="baseUrl"
            :label="() => t('config.llm_set.base_url')"
            type="input"
            :prop="{ type: 'url', placeholder: baseUrlPlaceholder }"
          />
        </template>

        <!-- Downloadable plugin: install button (gray-area plugins show a risk
             confirmation first) -->
        <div v-if="isDownloadable" class="llm-install">
          <p class="llm-install-hint">
            {{ t('config.llm_set.not_installed') }}
          </p>
          <ab-button
            v-if="!confirmRisk"
            variant="primary"
            size="sm"
            :loading="busyProvider === llm.provider"
            @click="onInstall(llm.provider)"
          >
            {{ t('config.llm_set.install') }}
          </ab-button>
          <div v-else class="llm-risk">
            <p class="llm-risk-text">
              {{ t('config.llm_set.risk_notice') }}
            </p>
            <div class="llm-risk-actions">
              <ab-button
                size="sm"
                variant="secondary"
                @click="confirmRisk = false"
              >
                {{ t('config.llm_set.risk_cancel') }}
              </ab-button>
              <ab-button
                variant="danger"
                size="sm"
                :loading="busyProvider === llm.provider"
                @click="onInstall(llm.provider)"
              >
                {{ t('config.llm_set.risk_confirm') }}
              </ab-button>
            </div>
          </div>
        </div>

        <!-- Installed non-built-in provider: uninstall entry -->
        <div
          v-if="selected && !selected.builtin && selected.plugin_version"
          class="llm-uninstall"
        >
          <ab-button
            size="sm"
            variant="danger"
            :loading="busyProvider === selected.id"
            @click="onUninstall(selected.id)"
          >
            {{ t('config.llm_set.uninstall') }}
          </ab-button>
        </div>

        <!-- Timeout/cache/concurrency/circuit-breaker tuning items -->
        <advanced-section v-model:open="showTuning">
          <ab-setting
            v-for="item in tuningItems"
            :key="item.key"
            v-model:data="llm[item.key]"
            :label="() => item.label"
            type="input"
            css="w-72"
            :prop="{ type: 'number', min: 0 }"
          />
        </advanced-section>
      </div>
    </div>

    <llm-auth-dialog
      v-if="selected"
      v-model:show="showAuthDialog"
      :provider-id="selected.id"
      :display-name="selected.display_name"
      @connected="onAuthConnected"
    />
  </ab-fold-panel>
</template>

<style lang="scss" scoped>
.llm-section {
  display: flex;
  flex-direction: column;
  gap: 16px;
}

.llm-config {
  display: flex;
  flex-direction: column;
  gap: 16px;
  padding-top: 4px;
}

// Same width as the ab-field control column (.n-select raises specificity to override
// ab-field's width: auto)
.llm-config .model-select.n-select {
  @include forTablet {
    width: 200px;
  }
}

.llm-subscription,
.llm-install,
.llm-uninstall {
  display: flex;
  flex-direction: column;
  gap: 8px;
}

// The button sits at the right edge of the control column, not stretched into a full
// row
.llm-subscription,
.llm-uninstall {
  align-items: flex-end;
}

.llm-install > .ab-btn {
  align-self: flex-end;
}

.llm-connected {
  display: flex;
  align-items: center;
  gap: 8px;
}

.llm-install-hint {
  font-size: 12px;
  color: var(--color-text-secondary);
}

.llm-risk {
  display: flex;
  flex-direction: column;
  gap: 8px;
  padding: 10px 12px;
  border-radius: var(--radius-sm);
  background: transparent;
  border: 1px solid var(--color-border);
}

.llm-risk-text {
  font-size: 12.5px;
  color: var(--color-text);
}

.llm-risk-actions {
  display: flex;
  gap: 8px;
}
</style>

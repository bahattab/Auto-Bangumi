import { createSharedComposable, useLocalStorage } from '@vueuse/core';
import { router } from '@/router';
import { apiPasskey } from '@/api/passkey';
import {
  isWebAuthnSupported,
  registerPasskey,
  loginWithPasskey as webauthnLogin,
} from '@/services/webauthn';
import type { PasskeyItem } from '#/passkey';

export const usePasskey = createSharedComposable(() => {
  const message = useMessage();
  const { t } = useMyI18n();
  const { isLoggedIn } = useAuth();

  // State
  const passkeys = ref<PasskeyItem[]>([]);
  const loading = ref(false);
  const isSupported = ref(isWebAuthnSupported());
  // Marks that this browser has registered/used a passkey successfully; the login page then auto-prompts.
  // Browsers cannot query for usable credentials before login, so rely on local memory.
  const hasKnownPasskey = useLocalStorage('hasPasskey', false);

  // Load the Passkey list
  async function loadPasskeys() {
    if (!isLoggedIn.value) return;

    try {
      loading.value = true;
      passkeys.value = await apiPasskey.list();
    } catch (error) {
      console.error('Failed to load passkeys:', error);
    } finally {
      loading.value = false;
    }
  }

  // Register a new Passkey
  async function addPasskey(deviceName: string): Promise<boolean> {
    try {
      await registerPasskey(deviceName);
      hasKnownPasskey.value = true;
      message.success(t('passkey.register_success'));
      await loadPasskeys();
      return true;
    } catch (error: unknown) {
      // Don't show duplicate message if axios interceptor already handled it
      if (error && typeof error === 'object' && 'status' in error) {
        return false;
      }
      const errorMessage =
        error instanceof Error ? error.message : String(error);
      message.error(`${t('passkey.register_failed')}: ${errorMessage}`);
      return false;
    }
  }

  // Log in with a Passkey
  // silent: authentication auto-prompted by the login page. On user cancel/failure, fall back quietly to the password form
  // without an error message
  async function loginWithPasskey(
    username?: string,
    options: { silent?: boolean } = {}
  ): Promise<boolean> {
    try {
      await webauthnLogin(username);
      hasKnownPasskey.value = true;
      isLoggedIn.value = true;
      message.success(t('notify.login_success'));
      // Password login navigates in useAuth; passkey login used to miss this step, so it succeeded
      // but stayed on the login page (#stuck on login, no redirect)
      await router.replace({ name: 'Index' });
      return true;
    } catch (error: unknown) {
      if (error && typeof error === 'object' && 'status' in error) {
        // API error: already reported by the axios interceptor, and does not mean the credential is invalid
        return false;
      }
      if (options.silent && error instanceof DOMException) {
        // The WebAuthn ceremony was cancelled/unavailable (user cancel, no credential on device, Safari's
        // gesture restriction; browsers deliberately do not distinguish these). Clear the auto-prompt memory
        // so the login page does not show a doomed prompt every time; the next successful passkey login
        // remembers it again.
        hasKnownPasskey.value = false;
        return false;
      }
      const errorMessage =
        error instanceof Error ? error.message : String(error);
      message.error(`${t('passkey.login_failed')}: ${errorMessage}`);
      return false;
    }
  }

  // Delete a Passkey
  async function deletePasskey(passkeyId: number): Promise<boolean> {
    try {
      await apiPasskey.delete({ passkey_id: passkeyId });
      message.success(t('passkey.delete_success'));
      await loadPasskeys();
      if (passkeys.value.length === 0) {
        hasKnownPasskey.value = false;
      }
      return true;
    } catch {
      message.error(t('passkey.delete_failed'));
      return false;
    }
  }

  return {
    // State
    passkeys,
    loading,
    isSupported,
    hasKnownPasskey,

    // Methods
    loadPasskeys,
    addPasskey,
    loginWithPasskey,
    deletePasskey,
  };
});

<script lang="ts" setup>
import { FingerprintPattern, Lock, User } from '@lucide/vue';

definePage({
  name: 'Login',
});

const { user, login } = useAuth();
const { isSupported, hasKnownPasskey, loginWithPasskey } = usePasskey();

const isPasskeyLoading = ref(false);
const isLoginLoading = ref(false);

async function handlePasskeyLogin(silent = false) {
  if (isPasskeyLoading.value) return;
  isPasskeyLoading.value = true;
  try {
    // Pass username if provided, otherwise use discoverable credentials mode
    await loginWithPasskey(user.username || undefined, { silent });
  } finally {
    isPasskeyLoading.value = false;
  }
}

// This browser has used a passkey successfully: auto-prompt authentication when the login page opens;
// if the user cancels, fall back quietly to the password form (and stop auto-prompting, see usePasskey).
// No auto-prompt on the redirect right after an explicit logout (sessionStorage flag).
onMounted(() => {
  if (sessionStorage.getItem('suppressPasskeyAutoPrompt')) {
    sessionStorage.removeItem('suppressPasskeyAutoPrompt');
    return;
  }
  if (isSupported.value && hasKnownPasskey.value) {
    handlePasskeyLogin(true);
  }
});

async function handleLogin() {
  if (isLoginLoading.value) return;
  isLoginLoading.value = true;
  try {
    await login();
  } finally {
    isLoginLoading.value = false;
  }
}
</script>

<template>
  <div class="page-login">
    <!-- Animated background -->
    <div class="login-bg">
      <div class="login-bg-gradient" />
      <div class="login-bg-pattern" />
    </div>

    <!-- Login card -->
    <div class="login-card">
      <!-- Logo / Brand -->
      <div class="login-header">
        <div class="login-logo">
          <!-- Light mode: colored logo, Dark mode: light logo -->
          <img src="/images/logo.svg" alt="AutoBangumi" class="logo-dark" />
          <img
            src="/images/logo-light.svg"
            alt="AutoBangumi"
            class="logo-light"
          />
        </div>
        <h1 class="login-title">AutoBangumi</h1>
        <p class="login-subtitle">
          {{ $t('login.title') }}
        </p>
      </div>

      <!-- Form -->
      <form class="login-form" @submit.prevent="handleLogin">
        <div class="input-group">
          <label for="login-username" class="input-label">
            {{ $t('login.username') }}
          </label>
          <div class="input-wrapper">
            <User class="input-icon" :size="18" />
            <input
              id="login-username"
              v-model="user.username"
              type="text"
              autocomplete="username"
              :placeholder="$t('login.username')"
              class="login-input"
            />
          </div>
        </div>

        <div class="input-group">
          <label for="login-password" class="input-label">
            {{ $t('login.password') }}
          </label>
          <div class="input-wrapper">
            <Lock class="input-icon" :size="18" />
            <input
              id="login-password"
              v-model="user.password"
              type="password"
              autocomplete="current-password"
              :placeholder="$t('login.password')"
              class="login-input"
            />
          </div>
        </div>

        <!-- Actions -->
        <div class="login-actions">
          <!-- type=submit: the form needs a submit button, otherwise Enter in the password field does not trigger
               implicit submission (browsers skip it without a button when there are two inputs) -->
          <ab-button
            type="submit"
            variant="primary"
            block
            :loading="isLoginLoading"
            :disabled="isLoginLoading"
          >
            {{ $t('login.login_btn') }}
          </ab-button>

          <ab-button
            v-if="isSupported"
            variant="secondary"
            block
            :disabled="isPasskeyLoading"
            @click="handlePasskeyLogin()"
          >
            <template #icon>
              <FingerprintPattern :size="16" />
            </template>
            {{ $t('login.passkey_btn') }}
          </ab-button>
        </div>
      </form>
    </div>
  </div>
</template>

<style lang="scss" scoped>
.page-login {
  position: relative;
  // Scrollable when content is taller than the viewport (landscape phone); safe center avoids clipping the overflow at the top
  min-height: 100dvh;
  display: flex;
  align-items: safe center;
  justify-content: center;
  padding: 24px 0;
  overflow-x: hidden;
}

// Animated background
.login-bg {
  position: fixed;
  inset: 0;
  z-index: 0;
  overflow: hidden;
}

.login-bg-gradient {
  position: absolute;
  inset: 0;
  background: var(--color-bg);

  &::before,
  &::after {
    content: '';
    position: absolute;
    border-radius: 50%;
    filter: blur(100px);
    opacity: 0.6;
    animation: float 20s ease-in-out infinite;
    will-change: transform;
  }

  &::before {
    width: 600px;
    height: 600px;
    background: var(--color-primary);
    top: -200px;
    inset-inline-end: -100px;
    opacity: 0.15;
  }

  &::after {
    width: 500px;
    height: 500px;
    background: var(--color-accent);
    bottom: -150px;
    inset-inline-start: -100px;
    opacity: 0.1;
    animation-delay: -10s;
  }
}

.login-bg-pattern {
  position: absolute;
  inset: 0;
  background-image: radial-gradient(var(--color-border) 1px, transparent 1px);
  background-size: 32px 32px;
  opacity: 0.5;
}

@keyframes float {
  0%,
  100% {
    transform: translate(0, 0) scale(1);
  }
  33% {
    transform: translate(30px, -30px) scale(1.05);
  }
  66% {
    transform: translate(-20px, 20px) scale(0.95);
  }
}

@media (prefers-reduced-motion: reduce) {
  .login-bg-gradient::before,
  .login-bg-gradient::after {
    animation: none;
  }
}

// Login card
.login-card {
  position: relative;
  z-index: 1;
  width: 100%;
  max-width: 400px;
  margin: 0 var(--layout-padding);
  padding: 40px 32px;
  background: color-mix(in srgb, var(--color-surface) 80%, transparent);
  backdrop-filter: blur(20px);
  -webkit-backdrop-filter: blur(20px);
  border-radius: var(--radius-xl);
  border: 1px solid var(--color-border);
  box-shadow:
    var(--shadow-lg),
    0 0 0 1px color-mix(in srgb, var(--color-white) 5%, transparent) inset;

  @media (max-width: 480px) {
    padding: 32px 24px;
    margin: 0 16px;
  }
}

// Header
.login-header {
  text-align: center;
  margin-bottom: 32px;
}

.login-logo {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 72px;
  height: 72px;
  margin-bottom: 16px;

  img {
    width: 100%;
    height: 100%;
    object-fit: contain;
  }

  // Light mode: show colored logo
  .logo-dark {
    display: block;
  }
  .logo-light {
    display: none;
  }
}

// Dark mode: show white logo
:global(.dark) .login-logo {
  .logo-dark {
    display: none;
  }
  .logo-light {
    display: block;
  }
}

.login-title {
  font-size: 24px;
  font-weight: 600;
  color: var(--color-text);
  margin: 0 0 4px;
  letter-spacing: -0.02em;
}

.login-subtitle {
  font-size: 14px;
  color: var(--color-text-muted);
  margin: 0;
}

// Form
.login-form {
  display: flex;
  flex-direction: column;
  gap: 20px;
}

.input-group {
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.input-label {
  font-size: 13px;
  font-weight: 500;
  color: var(--color-text-secondary);
  padding-inline-start: 2px;
}

.input-wrapper {
  position: relative;
  display: flex;
  align-items: center;
}

.input-icon {
  position: absolute;
  inset-inline-start: 14px;
  color: var(--color-text-muted);
  pointer-events: none;
  transition: color var(--transition-fast);
}

.login-input {
  width: 100%;
  height: 34px;
  padding: 0 14px 0 44px;
  font-size: 14px;
  color: var(--color-text);
  background: var(--color-surface);
  border: 1px solid var(--color-border);
  border-radius: var(--radius-sm);
  outline: none;

  // Same height as ab-button: 34px desktop, 44px touch
  @include forTouch {
    height: var(--touch-target);
  }
  transition:
    border-color var(--transition-fast),
    box-shadow var(--transition-fast),
    background-color var(--transition-fast);

  &::placeholder {
    color: var(--color-text-muted);
  }

  &:hover {
    border-color: var(--color-border-hover);
  }

  &:focus {
    border-color: var(--color-primary);
    box-shadow: 0 0 0 3px
      color-mix(in srgb, var(--color-primary) 15%, transparent);
    background: var(--color-surface);

    ~ .input-icon,
    + .input-icon {
      color: var(--color-primary);
    }
  }

  // When input has value, also highlight icon
  &:not(:placeholder-shown) ~ .input-icon,
  &:not(:placeholder-shown) + .input-icon {
    color: var(--color-text-secondary);
  }
}

// Fix icon color on focus (sibling selector)
.input-wrapper:focus-within .input-icon {
  color: var(--color-primary);
}

// Actions
.login-actions {
  display: flex;
  flex-direction: column;
  gap: 12px;
  margin-top: 8px;
}
</style>

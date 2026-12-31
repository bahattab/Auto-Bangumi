/**
 * #1145: the router guard first calls useAuth() → useMessage() inside app.runWithContext().
 * A discrete app created then looks up n-message-provider from the outer app, so message is undefined,
 * message.success throws after a successful login, and the redirect never happens.
 */
import { describe, expect, it } from 'vitest';
import { createApp } from 'vue';
import { useMessage } from '@/hooks/useMessage';

describe('useMessage', () => {
  it('should return a working message API when first called inside app.runWithContext', () => {
    const app = createApp({});

    const message = app.runWithContext(() => useMessage());

    expect(typeof message?.success).toBe('function');
  });
});

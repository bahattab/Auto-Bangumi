# Passkey Settings

![passkey](/image/en/config/passkey.png){width=700}{class=ab-shadow-card}

Passkey settings manage WebAuthn / Passkey credentials for the current account.

- **Add Passkey**: enter a device name, then complete the browser or OS verification prompt.
- **Delete**: remove a device credential.
- **Last used**: shown after a credential has been used.
- **Synced**: indicates a multi-device passkey.

::: tip
Passkey changes are saved immediately. They do not require **Save & restart**. Your browser must support WebAuthn; reverse-proxy deployments should use a correct HTTPS origin and domain.
:::

## Related Security Configuration

Advanced deployments can set these keys in the `security` section:

| Key | Description |
| --- | --- |
| `webauthn_rp_id` | WebAuthn Relying Party ID. When empty, it is inferred from the request headers |
| `webauthn_origin` | Expected WebAuthn origin. When empty, it is inferred from the request headers |

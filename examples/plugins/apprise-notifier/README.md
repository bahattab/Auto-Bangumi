# Apprise Notifications

Forwards notifications to over a hundred services such as Telegram, Discord and email through an [Apprise API](https://github.com/caronc/apprise-api) server. The plugin does not depend on the `apprise` library; it only calls the HTTP API.

- `@provider(points.NOTIFIER, id="apprise")`: returns a `NotifierFactory`
- With Apprise URLs set: `POST {server}/notify/` with the body `{"urls", "title", "body"}`; multiple URLs are joined with commas into one string
- Otherwise the config key is used: `POST {server}/notify/{config_key}` with the body `{"title", "body"}`; the URLs are stored on the server
- When neither is set, `send` returns `False` and "Test" says that one of them is required
- Any HTTP 2xx is success

## Set up an Apprise API server

Run a `caronc/apprise` container yourself, for example:

```bash
docker run -d --name apprise -p 8000:8000 caronc/apprise:latest
```

When it is on the same Docker network as AutoBangumi, the server address can be `http://apprise:8000`. To use a config key, first save the notification URLs in the Apprise web interface (`http://<server>:8000/cfg/<config-key>`).

## Configuration

| Field | Description |
| --- | --- |
| `server` | Apprise API server address, default `http://apprise:8000` |
| `urls` | Optional: Apprise URLs, such as `tgram://bottoken/ChatID`; separate multiple URLs with commas or newlines; when set, the config key is ignored. The URLs contain tokens, so this is a secret field and only a mask is returned when the config is read |
| `config_key` | Optional: config key saved on the server |

## Install

```bash
cp -r examples/plugins/apprise-notifier config/plugins/local/
```

In Settings → Plugins, turn on "Allow unsigned plugins", enable the plugin and fill in the server and the URLs (or config key). Then, in Settings → Notification → Add Provider, select the type `apprise`.

## Test

```bash
cd examples/plugins/apprise-notifier
uv add ../autobangumi_sdk-0.6.0-py3-none-any.whl   # The SDK is not on PyPI: use the actual path of the downloaded wheel
uv run pytest
```

---

Based on the implementation by @LTSlw in [#942](https://github.com/EstrellaXD/Auto_Bangumi/pull/942)

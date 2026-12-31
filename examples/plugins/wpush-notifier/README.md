# WPUSH Notifications

Sends notifications to [WPUSH](https://wpush.cn), which supports WeChat, SMS, email and other channels.

- `@provider(points.NOTIFIER, id="wpush")`: returns a `NotifierFactory`
- POSTs JSON to `https://api.wpush.cn/api/v1/send`: `apikey`, `title`, `content`, `channel`, plus `topic_code` when a topic code is set
- Success requires HTTP 2xx and a returned `code` of 0; otherwise `send` returns `False` and "Test" shows the error message returned by WPUSH

## Configuration

| Field | Description |
| --- | --- |
| `apikey` | The apikey from the WPUSH console (secret field) |
| `channel` | Push channel, default `wechat` |
| `topic_code` | Optional: topic (group) code |

## Install

```bash
cp -r examples/plugins/wpush-notifier config/plugins/local/
```

In Settings → Plugins, turn on "Allow unsigned plugins", enable the plugin and fill in the apikey. Then, in Settings → Notification → Add Provider, select the type `wpush`.

## Test

```bash
cd examples/plugins/wpush-notifier
uv add ../autobangumi_sdk-0.6.0-py3-none-any.whl   # The SDK is not on PyPI: use the actual path of the downloaded wheel
uv run pytest
```

---

Based on the implementation by @anhao in [#1116](https://github.com/EstrellaXD/Auto_Bangumi/pull/1116)

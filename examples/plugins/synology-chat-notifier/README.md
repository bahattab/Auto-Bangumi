# Synology Chat Notifications (example plugin)

Sends notifications to a Synology Chat incoming webhook. It demonstrates:

- `@provider(points.NOTIFIER, id="synology-chat")`: returns a `NotifierFactory`
- The webhook URL contains a token, so it is declared with `secret_field` and only a mask is returned when the config is read
- When the backend returns HTTP 200 with `{"success": false}`, `send` also returns `False`
- The contract suite `NotifierContract`

## Get the webhook URL

In Synology Chat, open "Integration → Incoming Webhooks", create one and copy its URL (like `https://<nas>:5001/webapi/entry.cgi?api=SYNO.Chat.External&method=incoming&version=2&token=...`).

The request is the form field `payload=<JSON>`, where the JSON is `{"text": "title\nbody"}`. When `notification.base_url` is configured, single-episode notifications carry the poster URL in `file_url`; Chat downloads and shows the image, so the poster URL must be reachable by the NAS.

## Install

```bash
cp -r examples/plugins/synology-chat-notifier config/plugins/local/
```

In Settings → Plugins, turn on "Allow unsigned plugins", enable the plugin and fill in the webhook URL. Then, in Settings → Notification → Add Provider, select the type `synology-chat`.

## Test

```bash
cd examples/plugins/synology-chat-notifier
uv add ../autobangumi_sdk-0.6.0-py3-none-any.whl   # The SDK is not on PyPI: use the actual path of the downloaded wheel
uv run pytest
```

Related issue: [#887](https://github.com/EstrellaXD/Auto_Bangumi/issues/887)

# OneBot Notifications

Sends notifications to QQ private chats or groups through the [OneBot v11](https://github.com/botuniverse/onebot-11) HTTP API. Implementations such as NapCat, Lagrange.OneBot and LLOneBot all provide this API.

- `@provider(points.NOTIFIER, id="onebot")`: returns a `NotifierFactory`
- POSTs JSON to `{url}/send_private_msg` (`user_id`) or `{url}/send_group_msg` (`group_id`); the message is an array of message segments
- When an Access Token is set, sends `Authorization: Bearer <token>`
- Success requires HTTP 2xx and a response with `status == "ok"` or `retcode == 0`

## Configuration

| Field | Description |
| --- | --- |
| `url` | OneBot HTTP API address, such as `http://napcat:3000` |
| `access_token` | Optional: Access Token (secret field) |
| `message_type` | `private` (private chat) or `group` (group chat) |
| `target` | QQ number for private chat, group number for group chat |
| `send_poster` | Whether to attach the poster image, on by default |

## Posters

A plugin only gets the public poster URL given by the host, not the local poster file. To send posters you therefore need to configure `base_url` in Settings → Notification and make sure the OneBot implementation can reach that address; it downloads the image itself. Without it, only text is sent. The poster is sent as a separate message after the text: the send result reflects the text only, and an image failure (for example, the OneBot implementation cannot fetch the poster) does not affect the delivered text and nothing is resent.

## Install

```bash
cp -r examples/plugins/onebot-notifier config/plugins/local/
```

In Settings → Plugins, turn on "Allow unsigned plugins", enable the plugin and fill in the API address and target. Then, in Settings → Notification → Add Provider, select the type `onebot`.

## Test

```bash
cd examples/plugins/onebot-notifier
uv add ../autobangumi_sdk-0.6.0-py3-none-any.whl   # The SDK is not on PyPI: use the actual path of the downloaded wheel
uv run pytest
```

---

Based on the implementation by @AMYdd00 in [#1033](https://github.com/EstrellaXD/Auto_Bangumi/pull/1033)

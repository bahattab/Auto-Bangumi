# Slack Notifications (example plugin)

Sends notifications to a Slack [Incoming Webhook](https://api.slack.com/messaging/webhooks). It demonstrates:

- `@provider(points.NOTIFIER, id="slack")`: returns a `NotifierFactory`
- The webhook URL contains a key, so it is declared with `secret_field` and only a mask is returned when the config is read
- Success requires HTTP 2xx and the response body `ok`
- The contract suite `NotifierContract`

## Message format

The request body is `{"text": "*title*\nbody"}` (Slack mrkdwn, with `&`, `<` and `>` escaped). When `notification.base_url` is configured, single-episode notifications carry the poster: `blocks` is added (a text section and an image), and `text` is the summary in phone notifications. The poster URL must be reachable by Slack; if Slack cannot fetch the image it rejects the whole message with HTTP 400 `invalid_blocks`, and only in that case does the plugin retry once without `blocks`, as text only. Other failures such as an invalid token or rate limiting are not retried, to avoid sending duplicates.

## Install

```bash
cp -r examples/plugins/slack-notifier config/plugins/local/
```

In Slack, create an app, turn on Incoming Webhooks, add it to a channel and copy the webhook URL. In Settings → Plugins, turn on "Allow unsigned plugins", enable the plugin and fill in the URL. Then, in Settings → Notification → Add Provider, select the type `slack`.

## Test

```bash
cd examples/plugins/slack-notifier
uv add ../autobangumi_sdk-0.6.0-py3-none-any.whl   # The SDK is not on PyPI: use the actual path of the downloaded wheel
uv run pytest
```

Related issue: [#277](https://github.com/EstrellaXD/Auto_Bangumi/issues/277)

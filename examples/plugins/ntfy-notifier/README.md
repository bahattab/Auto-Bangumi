# ntfy Notifications (example plugin)

Sends notifications to an [ntfy](https://ntfy.sh) topic. It demonstrates:

- `@provider(points.NOTIFIER, id="ntfy")`: returns a `NotifierFactory`
- Credentials live in the plugin's `config_model`; the channel entry only carries the generic template
- `send` returns `False`, without raising, when the backend rejects a message
- The contract suite `NotifierContract`

## Install

```bash
cp -r examples/plugins/ntfy-notifier config/plugins/local/
```

In Settings → Plugins, turn on "Allow unsigned plugins", enable the plugin and fill in the topic. Then, in Settings → Notification → Add Provider, select the type `ntfy`.

## Test

```bash
cd examples/plugins/ntfy-notifier
uv add ../autobangumi_sdk-0.6.0-py3-none-any.whl   # The SDK is not on PyPI: use the actual path of the downloaded wheel
uv run pytest
```

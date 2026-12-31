# Event Webhook (example plugin)

POSTs selected events as JSON to a URL. It demonstrates:

- `@subscribe("*")` subscribes to all events and filters them by config
- `config_model` (the WebUI generates the form automatically) and `secret_field` (password box, masked when read)
- Testing with `ab_sdk.testing.create_plugin` without starting AutoBangumi

## Install

```bash
cp -r examples/plugins/webhook-on-event config/plugins/local/
```

In Settings → Plugins, turn on "Allow unsigned plugins", enable the plugin and fill in the URL.

## Test

```bash
cd examples/plugins/webhook-on-event
uv add ../autobangumi_sdk-0.6.0-py3-none-any.whl   # The SDK is not on PyPI: use the actual path of the downloaded wheel
uv run pytest
```

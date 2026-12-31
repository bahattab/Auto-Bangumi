# Filter Template Rename (example plugin)

A file name template with its own filters, such as `{bangumi_name|sanitize} S{season|pad:2}E{episode|pad:2}`. It demonstrates:

- `@provider(points.RENAME_STRATEGY)`: returns a `RenameStrategy`
- Raises `RenameSkipped` when no usable file name can be rendered: the host keeps the original name and notifies, and it does not count towards the circuit breaker
- Validates the template early in a `field_validator`, so a broken template is rejected on save
- The contract suite `RenameStrategyContract`

## Install

```bash
cp -r examples/plugins/template-rename config/plugins/local/
```

In Settings → Plugins, turn on "Allow unsigned plugins" and enable the plugin. Then, in Settings → Series management → Rename method, select `mini-template`.

## Test

```bash
cd examples/plugins/template-rename
uv add ../autobangumi_sdk-0.6.0-py3-none-any.whl   # The SDK is not on PyPI: use the actual path of the downloaded wheel
uv run pytest
```

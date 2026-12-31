# Custom RSS Site (example plugin)

Adds a site to the search box and attaches a cookie to that site's requests. It demonstrates:

- `@provider(points.SEARCH_SITE)`: returns a `SearchSite`
- `@hook(points.HTTP_REQUEST)`: a transform hook that returns a modified copy of the request; returning `None` means no change
- The contract suite `SearchSiteContract`

## Install

```bash
cp -r examples/plugins/custom-rss-site config/plugins/local/
```

In Settings → Plugins, turn on "Allow unsigned plugins", enable the plugin and fill in the search URL and cookie.

## Test

```bash
cd examples/plugins/custom-rss-site
uv add ../autobangumi_sdk-0.6.0-py3-none-any.whl   # The SDK is not on PyPI: use the actual path of the downloaded wheel
uv run pytest
```

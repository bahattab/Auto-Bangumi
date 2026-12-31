# Proxy And Reverse Proxy

## Proxy

![proxy](/image/en/config/proxy.png){width=700}{class=ab-shadow-card}

AutoBangumi supports HTTP, HTTPS and SOCKS5 proxies for RSS, search providers, TMDB, Bangumi, LLM providers and other outbound requests.

- **Enable**: enables the proxy.
- **Type**: `http`, `https` or `socks5`.
- **Host / Port**: proxy address and port.
- **Username / Password**: fill them when your proxy requires authentication. Values can reference environment variables.

Click **Save & restart** after changing proxy settings.

## `config.json`

Section: `proxy`

| Key | Description | Type | WebUI field | Default |
| --- | --- | --- | --- | --- |
| `enable` | Enable proxy | boolean | Enable | `false` |
| `type` | Proxy type | string | Type | `http` |
| `host` | Proxy host | string | Host | `""` |
| `port` | Proxy port | integer | Port | `0` |
| `username` | Proxy username | string | Username | `""` |
| `password` | Proxy password | string | Password | `""` |

## Reverse Proxy

If the main Mikan Project domain is unreachable, you can:

- Use the alternate domain `mikanime.tv` in place of `mikanani.me` in the RSS subscription link.
- Set up a reverse proxy with a service such as Cloudflare Workers, and replace the domain in the RSS.

## Cloudflare Workers Example

```js
const TELEGRAPH_URL = 'https://mikanani.me';
const MY_DOMAIN = 'https://yourdomain.com';

addEventListener('fetch', event => {
  event.respondWith(handleRequest(event.request));
});

async function handleRequest(request) {
  const url = new URL(request.url);
  url.host = TELEGRAPH_URL.replace(/^https?:\/\//, '');

  const modifiedRequest = new Request(url.toString(), {
    headers: request.headers,
    method: request.method,
    body: request.body,
    redirect: 'manual',
  });

  const response = await fetch(modifiedRequest);
  const contentType = response.headers.get('Content-Type') || '';

  if (contentType.includes('application/xml')) {
    const text = await response.text();
    const replacedText = text.replace(/https?:\/\/mikanani\.me/g, MY_DOMAIN);
    const modifiedResponse = new Response(replacedText, response);
    modifiedResponse.headers.set('Access-Control-Allow-Origin', '*');
    return modifiedResponse;
  }

  const modifiedResponse = new Response(response.body, response);
  modifiedResponse.headers.set('Access-Control-Allow-Origin', '*');
  return modifiedResponse;
}
```

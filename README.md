# 9router web backend for Hermes Agent

This plugin adds a `9router` web backend to [Hermes Agent](https://github.com/NousResearch/hermes-agent). With it, the `web_search` and `web_extract` tools send their requests to your [9router](https://github.com/decolua/9router) instead of calling Tavily directly. 9router keeps all of your Tavily API keys and chooses the key for each request, so you never change keys in Hermes.

The agent sees the same tools and the same result format as with the built-in Tavily backend. [GLOSSARY.md](GLOSSARY.md) defines the terms this README uses.

## Requirements

- Hermes Agent 1.0.0 or later. The plugin was tested with Hermes Agent v1.0.0+442.g7c3dac9.
- 9router with at least one Tavily connection. The plugin was tested with 9router 0.5.128.

## Install

1. Install and enable the plugin:

   ```sh
   hermes plugins install makayasa/hermes-9router-tavily --enable
   ```

2. Answer the two prompts. The installer first prints `Warning: custom (unreviewed) source`, because the plugin is not in the Hermes plugin catalog. The installer saves your answers to the `.env` file of your Hermes profile.

   - `NINEROUTER_BASE_URL` is the 9router URL, such as `http://localhost:20128`. You may leave out `/v1`.
   - `NINEROUTER_API_KEY` is a router key. Leave it blank only when Hermes reaches 9router through localhost on the same machine and **Require API key** is off in the 9router dashboard. From any other machine, 9router always requires a valid router key. When you leave it blank, the installer prints "Skipped", which is expected.

3. Make 9router the web backend for both tools:

   ```sh
   hermes config set web.backend 9router
   ```

   You can also choose 9router as the web backend in `hermes tools`.

To change the URL or the router key later, run `hermes plugins config web-9router`.

Hermes keeps plugins and settings per profile. For another profile, run both commands again with `hermes -p <profile>`.

The installer reloads the plugins of a running Hermes gateway. If the installer asks for a restart instead, run `hermes gateway restart`.

## Use an existing provider entry

If Hermes already uses 9router for models through a provider entry named `9router`, leave both answers blank. The plugin reads the 9router URL and the router key from that entry in `~/.hermes/config.yaml`:

```yaml
providers:
  9router:
    base_url: http://localhost:20128/v1
    key_env: HERMES_CUSTOM_9ROUTER_API_KEY
```

`NINEROUTER_BASE_URL` and `NINEROUTER_API_KEY` override the entry. Each variable replaces only its own field.

## Settings

The plugin reads these variables from the `.env` file of your Hermes profile.

| Variable | Default | Purpose |
| --- | --- | --- |
| `NINEROUTER_BASE_URL` | `base_url` of the `9router` provider entry | The 9router URL. Without a path, the plugin adds `/v1`. The installer asks for it. |
| `NINEROUTER_API_KEY` | The key of the `9router` provider entry | A router key. It may be blank only when Hermes reaches 9router through localhost on the same machine and **Require API key** is off in the 9router dashboard. The installer asks for it. |
| `NINEROUTER_WEB_PROVIDER` | `tavily` | The upstream provider for search and fetch. Use a 9router provider ID, such as `exa`, or the name of a 9router combo. |

To send only `web_search` through 9router, set `web.search_backend: 9router` instead of `web.backend`.

## How it works

| Hermes tool | Request to 9router | What Hermes receives |
| --- | --- | --- |
| `web_search` | `POST <base>/search` with `provider`, `query`, and `max_results`, capped at 20 | The title, URL, and snippet of each result |
| `web_extract` | One `POST <base>/web/fetch` per URL, sent in parallel | The title and text of each page |

Each request carries `Authorization: Bearer <router key>` when a router key is set.

## Limits

- 9router picks the Tavily key. With its default strategy, 9router uses the first working key until that key fails, then moves to the next one. To spread requests over all keys, set the Tavily strategy to round-robin in 9router.
- 9router refuses to fetch private, LAN, and `.local` addresses. `web_extract` returns an error for those URLs.
- Each URL in `web_extract` is a separate request to 9router and to Tavily. A batch of URLs may use more Tavily credits than one direct Tavily call with the same URLs.
- When a 9router call fails, for example because 9router is unreachable or every key has hit its limit, Hermes retries that call once through its free keyless backends. Hermes marks that result with `rescued_from: 9router`. Set `web.keyless_rescue: false` to get the 9router error instead.
- The plugin imports helpers from `plugins/web/_common.py` in Hermes, and that module is not a public API. A Hermes update can break the plugin. Open an issue when that happens.

## Why not `TAVILY_BASE_URL`

The built-in Tavily backend can send its requests to another host through `TAVILY_BASE_URL`. That does not work with 9router, because the 9router API differs from the Tavily API. 9router uses other paths, needs a `provider` field, fetches one URL per request, and returns `snippet` where Tavily returns `content`.

## Development

Run the tests with the test interpreter of your Hermes checkout:

```sh
~/.hermes/hermes-agent/scripts/run-in-hermes-env sh -c 'exec "$__HERMES_TEST_PYTHON" -m pytest tests -q'
```

The tests mock every HTTP call and give Hermes a temporary home directory, so they never touch `~/.hermes`. If your Hermes checkout is in another folder, change the path in the command and set `HERMES_AGENT_REPO` to that folder.

## License

MIT. See [LICENSE](LICENSE).

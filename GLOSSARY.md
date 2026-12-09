# 9router web backend

The vocabulary of a Hermes Agent plugin that sends Hermes web tool calls through a 9router instance. The word "provider" means different things in Hermes and in 9router, so this file names each one.

## Language

### Hermes

**Web backend**:
The component that Hermes calls to serve `web_search` and `web_extract`. This plugin adds the `9router` web backend.
_Avoid_: web provider, search provider

**Provider entry**:
The Hermes model-provider configuration named `9router`, holding the 9router address and the router key.
_Avoid_: custom provider, endpoint

**Extract**:
The Hermes operation that reads the content of one or more web pages.
_Avoid_: scrape, crawl

**Keyless rescue**:
The single retry that Hermes makes through its free keyless web backends after a web call fails.
_Avoid_: fallback

### 9router

**Router key**:
An API key issued by 9router to a client such as Hermes.
_Avoid_: API key, token

**Upstream provider**:
The search or fetch service that 9router forwards a request to, such as Tavily or Exa, or a 9router combo of several services.
_Avoid_: provider, engine

**Upstream key**:
An API key for an upstream provider, such as a Tavily key. Upstream keys live in 9router, and Hermes never sees them.
_Avoid_: API key, Tavily key when the upstream provider may differ

**Key rotation**:
The choice 9router makes of the upstream key that serves a request, including the move to another key after one fails.
_Avoid_: load balancing, failover

**Fetch**:
The 9router operation that reads the content of one URL. One extract becomes one fetch per URL.
_Avoid_: extract, scrape

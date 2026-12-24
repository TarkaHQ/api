# Agent Host Compose contracts

These files are the public, versioned definitions for Tarka's built-in Agent
Host templates. They use the standard Compose model plus the `x-tarka`
extension for public routes, product tier, variable prompts, persistent volume
sizes, and template-driven onboarding metadata.

| Template | Tier | Services | Upstream starting point |
| --- | --- | ---: | --- |
| OpenClaw | Core | 2 | [Coolify OpenClaw](https://github.com/coollabsio/coolify/blob/main/templates/compose/openclaw.yaml) |
| Hermes Agent | Core | 2 | [Coolify Hermes Agent with Web UI](https://github.com/coollabsio/coolify/blob/main/templates/compose/hermes-agent-with-webui.yaml) |
| n8n | Core | 1 | [Official n8n Docker image](https://github.com/n8n-io/n8n/tree/n8n%402.41.3/docker/images/n8n) |
| NVIDIA Auto Ontology | Core | 5 | [NVIDIA Auto Ontology 1.4.0](https://github.com/NVIDIA/auto-ontology/releases/tag/v1.4.0) |
| Onyx | Pro | 9 | [biralo-studio/onyx-docker-compose](https://github.com/biralo-studio/onyx-docker-compose/blob/main/docker-compose.yml) |

Tarka adapts the upstream files for the managed Kubernetes runtime: images are
pinned by immutable multi-platform digest, resource reservations and limits are
explicit, persistent volumes have quotas, public routes are declared, and
secrets are supplied through Agent Host variables. These are therefore not
drop-in replacements for the upstream projects' local-development files.

New hosts default to [DeepSeek V4.1 Flash](https://tarkahq.com/inference/deepseek-v4-1-flash/)
(`deepseek-v4.1-flash`). Standard inference calls use the
[pay-as-you-go rates](https://tarkahq.com/inference/deepseek-v4-1-flash/#prepaid).
An update that omits the model keeps the host’s existing choice.

Use `template_id: auto-ontology` with `AUTO_ONTOLOGY_ADMIN_EMAIL` and the
secret `AUTO_ONTOLOGY_ADMIN_PASSWORD` (16–64 characters). The managed runtime
initializes the database and first administrator, supplies per-App secrets,
and configures chat, embeddings and reranking through the local gateway.
Set `TARKA_SAMPLE_DATA` to the string `"true"` to authorize one-time, metered
setup of a small sales example. API requests default to `"false"`. Subsequent
questions and user-initiated indexing can also incur model usage charges.
Chat calls use the selected model's rates. The two Nemotron utilities are
currently listed at zero in the Tarka catalog.
Only the web UI is public. Connect a project MCP Gateway to the App's
private `mcp` service on port 3003 at `/mcp` with a dedicated Viewer API token.

The Onyx template requires an initial administrator email, a unique
administrator password, and an authentication signing secret. Its backend
first starts on a pod-local listener; Tarka registers, authenticates, and
verifies that administrator before Onyx binds its service port. Only the Onyx
web proxy is published. This prevents an Internet client from claiming the
first-account administrator role on a fresh deployment.

Every running Agent Host also receives a private platform gateway at
`http://tarka`. Agent workloads call the OpenAI-compatible inference API at
`http://tarka/v1` without supplying a customer API key. A host-bound service
identity is held only by that gateway and is rejected by Tarka's public API
surfaces. The same gateway serves database records, object storage, Git,
the project's API and MCP gateways, compute invocation and project secrets;
the routes shared by every compute profile are defined in
[`../compute/README.md`](../compute/README.md).

## Your own model endpoint

A host can run its chat model on an OpenAI-compatible endpoint the customer
brings, such as OpenRouter, OpenAI, Vercel AI Gateway, Together, Groq,
Fireworks, DeepSeek or a self-hosted server, with the customer's own key. Set
it in `runtime.model_endpoint` (`base_url`, `model`, `api_key`) instead of
`runtime.primary_model_alias`. `base_url` must be HTTPS on port 443 and a
public DNS name, not an IP address. `model` must not be one of the host's
Tarka utility models, since the gateway routes by model ID.

Nothing in the stack changes. Workloads still call `http://tarka/v1`, and the
managed runtimes are configured with the endpoint's model ID. The platform
gateway sends requests for that model (`/chat/completions`, `/completions`
and `/responses`) to `base_url` with the key as a Bearer token, and lists the
model in `GET /v1/models`. Requests for every other model, including the
host's utility models for speech, OCR, embeddings and rerank, still go to
Tarka with the host's own identity.

The key is encrypted with the host's other secrets, mounted only into the
platform gateway, and never returned or placed in the stack's own containers.
A configuration read returns `base_url` and `model` with
`preserve_existing_api_key` set; send that flag back to keep the key while the
host name stays the same. A stored key is never sent to another host, so a
move to another provider needs a new key. A secret bundle can supply the key
under the name `TARKA_MODEL_API_KEY`, which is reserved: no stack variable may
use it and no Compose file may mention it. An update that names neither a
Tarka model nor an endpoint keeps the host's current choice; naming a Tarka
model moves the host off its endpoint and discards the key.

The provider bills the model's usage under the customer's agreement with it.
Tarka bills the host's compute, storage and network as usual, and records no
token usage or content for these requests.

The router does not accept some Responses input items, such as `item_reference`
(an earlier reply referred to by ID), and refuses the request with 400
`unsupported_input_item_type`. Inside a host, the gateway turns that refusal
into a 404 with the same code, so clients that fall back from the Responses API
on a 404, such as n8n's Assistant, retry on Chat Completions with the full
history. Other clients should send earlier items in full or use Chat
Completions.

Schema version 2 templates declare a managed runtime profile and the messaging
gateways supported by that exact runtime. The profile selects a live Tarka chat
model, caps active context at roughly 80K tokens, enables automatic compaction,
and publishes utility-model modalities. Gateway YAML is non-secret; bot tokens
and other credentials are supplied as separately encrypted variables.

`catalog.json` is the machine-readable release index. Its SHA-256 checksums
cover the exact Compose bytes consumed by the infrastructure repository. CI
rejects mutable image references, metadata/catalog drift, and checksum drift.

## CPU and memory

The standard managed templates share a two-vCPU maximum across their application
services. Their CPU scheduling requests are lower so idle hosts do not reserve
two full cores:

| Template | CPU request | CPU limit | Memory request | Memory limit |
| --- | ---: | ---: | ---: | ---: |
| Hermes Agent | 625m | 2 vCPU | 2.25 GiB | 7 GiB |
| OpenClaw, including browser | 750m | 2 vCPU | 3 GiB | 8 GiB |
| n8n | 500m | 2 vCPU | 1 GiB | 3 GiB |

These are aggregate application resources. The private platform gateway and
optional Signal bridge have separate, bounded overhead. Onyx remains a larger
multi-service template with its existing resource profile.

The core tier's 10 GiB memory quota is an upper bound, not an allocation of
physical RAM. Processes use physical memory as needed; a memory limit does not
preallocate empty pages. Kubernetes still accounts for each explicit memory
request when scheduling and admitting workloads. Requests are not automatically
reduced while a host is idle, and a process that retains allocations may need
to release them before its actual memory usage falls.

Hermes `0.21.2-tarka.2` and OpenClaw `2026.9.4-tarka.2` reduce CPU only; their
memory requests, memory limits, persistent volumes, and image digests are
unchanged. Existing saved revisions keep their previous CPU resources until
the owner applies the updated template through the normal configuration flow.

## n8n

The n8n template creates the initial owner using `N8N_OWNER_EMAIL` and the
encrypted `N8N_OWNER_PASSWORD` input before opening its public listener. Later
password, email, and MFA changes belong in n8n and survive host restarts. The
initial inputs do not reset an existing owner. The controller supplies the
public editor and webhook URLs from the assigned hostname.

Select **Tarka Inference** as the OpenAI credential in a workflow. This native
credential points at `http://tarka/v1`; its `tarka-local` key is a non-secret
SDK compatibility marker, replaced by the private platform gateway. The
reserved credential ID `tarkaInference` is refreshed on startup; create a
separate credential for other providers. Use Chat Completions and a live Tarka
model such as `deepseek-v4.1-flash`, or, on a host with its own model
endpoint, that endpoint's model, which the credential's model list includes.
Support for the OpenAI Responses API, Assistants, or other provider-specific
APIs is not implied.

n8n's Assistant also starts on Tarka. When the template creates the owner, and
the Assistant has no model or search connection yet, it saves the Assistant's
model the way n8n's own "Connect a model" dialog does: an OpenAI-compatible
endpoint at `http://tarka/v1` with the `tarka-local` marker, and the host's
primary model. Its requests that refer back to an earlier reply are retried on
Chat Completions. The template also turns the Assistant's web search off. Both
remain ordinary n8n settings the owner can change. The host's key admits only
the host's own models, so after changing the host's model, change the
Assistant's model too. Before its first chat, n8n's Assistant also asks for a
code sandbox (Daytona or n8n's sandbox service), which the template does not
provide. Hosts created from `2.41.3-tarka.1` keep their Assistant settings.

SQLite, workflows, encrypted credentials, and n8n's generated encryption key
persist together on the 10 GiB `n8n-data` volume. The template runs one instance
and prunes execution history after seven days. Back up the whole volume,
including its encryption key. n8n workflow nodes control their own context
and memory; the platform runtime profile does not install automatic workflow
compaction. The default model and utility aliases are available in the managed
runtime environment.

## Custom stacks

Customers may also submit their own Compose file through the Agent Host API.
The runtime supports multi-service stacks using prebuilt images, named persistent
volumes, service dependencies, health checks, internal networking, and one or
more HTTP routes. Host mounts, privileged containers, host namespaces, devices,
external networks, and Docker socket access are intentionally rejected.
Custom stacks may opt selected services into the managed Tarka model environment
without pretending the platform can configure an arbitrary application's own
gateway or compaction implementation.

Dockerfile and Git builds are currently disabled, including public Git URLs
(`agent_host_remote_builds_disabled`). A published build field is not runtime
availability. Customer builds must remain off until an isolated per-build
runtime and a separately scoped publisher have been qualified.

Onyx `tarka.8` pairs the pinned modern backend with OpenSearch 3.6.0, matching
its upstream Compose dependency. The search service is private to the host,
with namespace isolation and no public route. It uses HTTP inside that boundary,
without the bundled demo users/certificates; it must never be exposed publicly.
It uses a new `opensearch-data` volume. Existing Vespa data is not converted or
silently reused: migrate/reindex explicitly before replacing an existing stack.

# Local Compose security and verification

This change is for the local Docker Compose stack in the personal fork. It
does not change deployed VCell environments or the Kubernetes/Flux manifests.
The stack is a single-user development setup, not a production security
boundary and not intended for LAN, public VPS or internet exposure.

## Local credentials and network

Copy the root `.env.example` to the ignored `.env`, restrict it to the owner
(`chmod 600 .env` on POSIX), and generate two distinct high-entropy values in
the owner's terminal (do not paste real credentials into a chat or Git).
Qdrant needs a random 32-byte key, for example from `openssl rand -hex 32`;
LiteLLM requires a separate `sk-`-prefixed value followed by random hex.
Populate the root file, then complete the existing ignored
`backend/.env`, `frontend/.env` and `litellm.env` using their examples.
Use the actual approved provider and authentication settings for any
separately authorized local run.

- Compose requires both credentials to be nonempty before it will render the
  configuration; there are no working default keys. The same root credentials
  are injected into the servers and backend, overriding stale duplicate values
  in service env files. Local backend startup additionally rejects short,
  blank, whitespace-containing or shared keys and an incorrectly prefixed
  LiteLLM key. Credentials are redacted in validation error strings and
  represented by SecretStr in settings.
- Qdrant enables its native [API key authentication](https://qdrant.tech/documentation/security/)
  with `QDRANT__SERVICE__API_KEY`; the backend SDK passes the matching key.
  LiteLLM's [proxy master key](https://docs.litellm.ai/docs/proxy/virtual_keys)
  is required for proxy admin requests; missing key raises before an HTTP
  client is opened. Virtual user keys and the existing local-model policy
  remain unchanged.
- Qdrant is on an internal vector network, LiteLLM on a separate proxy network.
  The backend joins both. Only frontend/backend development ports are published,
  at 127.0.0.1:3000 and 127.0.0.1:8000. The frontend build targets the loopback
  API; local backend CORS allows the configured frontend origin instead of all
  origins. Neither direct Qdrant port (6333/6334) nor LiteLLM port (4000) is
  published. A frontend container is not attached to either private network.
- Existing host-side Qdrant dashboard/notebook connections no longer work by
  default. Perform approved administration through a separately authorized
  local-only troubleshooting path or from within the backend container;
  do not reintroduce wildcard port bindings. Keys in process environment and
  the Docker configuration are visible to trusted Docker administrators.
  Do not publish `docker compose config` output with live credentials; use
  `docker compose config --quiet` for validation.

For non-Compose deployments the Qdrant API key remains optional for
compatibility with an older server that has not yet enabled authentication.
Supply the same key when that server is migrated. Enforce the server-side
authentication and rotate prior placeholder keys together before introducing
new settings on a live service. Do not turn on the local policy flag in
Kubernetes blindly.

## Immutable image references

Registry-only manifest metadata checked December 31, 2026 using
`docker buildx imagetools inspect` (no image layers pulled):

| Image | OCI index digest (linux/amd64 and linux/arm64 confirmed) |
| --- | --- |
| docker.io/qdrant/qdrant:latest | sha256:2cbc4543e574deb7df55e41eea0acfe577765ed5c3eebd850e9b6000466aeb23 |
| ghcr.io/berriai/litellm:main-stable | sha256:3da50b8ad7c69c7188b1da1bde3c42f0b60d87abdf4d931a374e916dfc041c31 |

These pins preserve a specific resolution of the previously floating tags;
they are not security attestations, image runtime results or approval to
deploy. Refresh deliberately after reviewing version/changelog, vulnerability
scan, platform availability, compatibility and rollback. The frontend/backend
Dockerfile base images and Kubernetes image references remain separate
qualification work.

## Verification

Run only synthetic, offline tests for ordinary development and PR CI:

```sh
python -m unittest discover -s tests -p test_compose_security.py -v
cd backend
poetry run pytest tests/ -q
```

The Compose tests parse the actual configuration using Docker Compose's
`config` subcommand, with temporary synthetic keys and files. They verify
missing/empty credentials fail, paired auth values, intended network
membership, loopback-only host publications and digest pins. The backend tests
mock Qdrant and HTTPX transport and verify strict local settings plus the
missing admin-key refusal. CI no longer creates a .env from GitHub secrets.
Existing Azure/model and upstream VCell API integration suites are explicitly
opt-in with `RUN_LLM_INTEGRATION_TESTS=1` and
`RUN_VCELL_INTEGRATION_TESTS=1` respectively; use them only with separate
authorization, approved test credentials and endpoints. Ordinary runs skip
both suites.

## Deployment gates (not run)

Before any live or shared service change, coordinate with the upstream
maintainers and deployment owner: agree Auth0 authorization for backend
mutation/admin routes (some Qdrant wrappers currently lack route authorization),
network policy, TLS, credential distribution/rotation, scoped provider keys,
secret management, image scanning/pinning and backup/rollback. CORS is not
authentication; localhost is not production authorization. Inspect local
model fallback and spend/budget policy separately. The current proxy/admin
key remains privileged. Run a separately approved isolated runtime test:
unauthenticated Qdrant REST/gRPC and LiteLLM requests refused, authorized
backend calls work, data migration and backup unaffected, no off-host
listeners. No such services or live requests were used for this patch.

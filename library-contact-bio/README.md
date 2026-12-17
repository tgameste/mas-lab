<!--
  Copyright (c) 2026 Cisco Systems, Inc. and its affiliates
  SPDX-License-Identifier: Apache-2.0
-->
# Contact-bio library

Seller-facing contact bios from the Cisco DSC HyperP bio service
(`infra/hyperp/vertex` with the `contact_bio_brief` prompt), ported from the ADK agent
in `demand-data-services/agents/contact-bio-agent`.

The service does the enrichment, identity resolution and writing. The agent calls it
for the right contacts and presents what comes back without adding to it.

| Item | Ref | What it is |
| --- | --- | --- |
| Tool | `contact-bio:generate-contact-bio` | Full bio for one email |
| Tool | `contact-bio:generate-contact-bios` | Compact bios for up to 10 emails |
| App | `contact-bio:contact-bio-agent` | The agent, with the original instructions |

## Configure

The DSC API key is the `dsc-api-key` secret in the mas-lab secret store. It is sent
only in the `apikey` header, only to the endpoint's https origin, and never in a URL,
log or error.

```bash
mas-ctl secrets set dsc-api-key          # paste the key when prompted
```

Optional settings (host environment):

| Variable | Default |
| --- | --- |
| `MAS_CONTACT_BIO_ENDPOINT` | `https://dsc.cisco.com/infra/hyperp/vertex` |
| `MAS_CONTACT_BIO_PROMPT` | `contact_bio_brief_v4` |
| `MAS_CONTACT_BIO_RUN_TAG` | `contact-bio-agent` |

## Test

```bash
uv run pytest library-contact-bio/tests -q
```

## Not ported

- Live ZoomInfo enrichment through the `zoominfo-access-agent`. It needs Google
  application-default credentials for a Vertex Agent Engine and spends ZoomInfo credits;
  bios are generated from the service's cached ZoomInfo data instead.
- ADK artifacts (`bio_<email>.json`). The complete JSON is in each result's `record`.
- The ADK wrapper, A2A server, Agent Engine adapter, Terraform and the Vertex eval set.

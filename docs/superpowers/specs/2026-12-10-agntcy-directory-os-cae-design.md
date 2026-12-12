<!--
  Copyright (c) 2026 Cisco Systems, Inc. and its affiliates
  SPDX-License-Identifier: Apache-2.0
-->
# AGNTCY Directory on the os-cae tenant

## Goal

Run an AGNTCY Directory in the OpenShift project `os-cae` and give `mas-ctl` two commands that publish an OASF record and search the Directory. The mas-lab backend and UI stay in `iofa-infra-rtp`. Agents do not call the Directory.

## Decisions

- Client is `dirctl`. `mas-ctl` shells out to it. There is no Python gRPC client and no Kubernetes Job.
- The Directory is reachable inside the cluster only. Authentication and SPIRE are off. There is no Route.
- The operator uses `oc port-forward` to `localhost:8888`. That is not a public Route.
- A NetworkPolicy allows pods in `iofa-infra-rtp` to open TCP 8888 to the apiserver.
- `mas-lab export --schema oasf` is documented in `lab/components/core/README.md` and is not implemented. This change does not add that exporter. `directory publish` accepts an OASF record file. A mas-lab manifest is refused.
- The PostgreSQL password is supplied at install time from the environment. It is not written into the repo.
- The Helm chart stays in the local checkout `/Users/theodoregamester/code_dev/agntcy/dir`. mas-lab stores only the OpenShift values overlay, the NetworkPolicy, and the install notes.

## Architecture

```text
operator laptop
  oc port-forward svc/dir-release-apiserver 8888:8888 -n os-cae
  mas-ctl directory publish record.json
  mas-ctl directory search <dirctl search args>

os-cae
  Helm release dir-release
    apiserver   ClusterIP :8888   authn off   authz off   SPIRE off   Route off
    reconciler
    Zot
    PostgreSQL  PVC storage class standard-csi
  NetworkPolicy dir-apiserver-from-iofa
    ingress TCP 8888 from namespace iofa-infra-rtp

iofa-infra-rtp
  mas-lab-backend and mas-lab-ui unchanged
```

The chart is `install/charts/dir` from the agntcy/dir checkout. Install layers `values-openshift.yaml` and then mas-lab's `values-os-cae.yaml`, so OpenShift security settings stay and the SPIRE and auth switches in the OpenShift file are turned back off.

## Deploy files

`deploy/openshift/directory/values-os-cae.yaml` sets:

- `apiserver.spire.enabled: false`
- `apiserver.config.authn.enabled: false`
- `apiserver.config.authz.enabled: false`
- `apiserver.route.enabled: false`
- `apiserver.config.database.postgres.host: dir-release-postgresql`
- `apiserver.reconciler.config.database.postgres.host: dir-release-postgresql`
- `apiserver.pvc.storageClassName: standard-csi`
- `apiserver.postgresql.primary.persistence.storageClass: standard-csi`

The file does not contain a password, a pull secret, or a Route host. Image repositories and tags stay on the chart defaults.

`deploy/openshift/directory/networkpolicy.yaml` selects the apiserver pods (the label `helm template` renders, expected `app.kubernetes.io/name: apiserver`) and allows ingress on TCP 8888 from namespaces labeled `kubernetes.io/metadata.name: iofa-infra-rtp`.

`deploy/openshift/directory/README.md` records the install, the port-forward, and the two `mas-ctl` commands.

Install, from the agntcy/dir checkout, after `helm dependency build` on `install/charts/dir/apiserver` and `install/charts/dir`:

```bash
test -n "$DIR_PG_PASSWORD"
helm install dir-release ./install/charts/dir \
  --namespace os-cae \
  -f install/charts/dir/values-openshift.yaml \
  -f <mas-lab>/deploy/openshift/directory/values-os-cae.yaml \
  --set apiserver.postgresql.auth.password="$DIR_PG_PASSWORD" \
  --timeout 20m
oc apply -f <mas-lab>/deploy/openshift/directory/networkpolicy.yaml
```

Before the install, `helm template` must show every PersistentVolumeClaim with `storageClassName: standard-csi`. If the Zot subchart emits a claim without that class, the values file gains the key that subchart reads, and the template check is run again.

If an image pull from `ghcr.io` fails, stop. This change does not switch registries.

## Commands

Register a lazy command `directory` in `ctl/src/mas/ctl/cli/main.py`, implemented as a Click group in `ctl/src/mas/ctl/cli/commands/directory.py`.

Shared flags on the group:

| Flag | Resolution |
| --- | --- |
| `--server-addr` | flag, else `DIRECTORY_CLIENT_SERVER_ADDRESS`, else `localhost:8888` |
| `--auth-mode` | flag, else `none` |

`directory publish PATH`

1. `PATH` must be one YAML or JSON document, parsed with a YAML parser, and the document must be a mapping. Multiple documents are an error.
2. If the mapping's `kind` is `mas`, `app`, `workflow`, or `agent` (any case), the command exits with an error that names the file and says to pass an OASF record. `dirctl` is not started.
3. Otherwise the command runs `dirctl` with argument list `--server-addr <addr> --auth-mode <mode> push <path>`. No shell.
4. The process exit code is `dirctl`'s exit code. stdout and stderr are inherited.

`directory search [ARGS...]`

Runs `dirctl --server-addr <addr> --auth-mode <mode> search [ARGS...]`. Arguments after `search` are forwarded unchanged. With no arguments, `dirctl search` still runs and its own message is the result.

If `dirctl` is not on `PATH`, both commands exit with an error that names `dirctl` and does not start a subprocess.

## Error handling

- Unreadable or non-mapping input fails before `dirctl` starts.
- A mas-lab `kind` fails before `dirctl` starts.
- A record the Directory rejects is a non-zero `dirctl` exit. mas-ctl does not rewrite that output.
- Connection failure (port-forward down, apiserver not ready) is a non-zero `dirctl` exit.

## Testing

`ctl/tests/test_directory_cli.py` uses a fake `dirctl` (no cluster, no network):

- `publish` of an OASF-shaped JSON file invokes `dirctl` with `--server-addr`, `--auth-mode none`, `push`, and that path.
- `--server-addr` and `DIRECTORY_CLIENT_SERVER_ADDRESS` override the default.
- `publish` of a file with `kind: agent` exits non-zero and does not invoke `dirctl`.
- `search` forwards the extra arguments.
- A missing `dirctl` exits non-zero and does not invoke a subprocess.

Deploy check, after the Helm release is installed:

- `oc get pods -n os-cae` shows the apiserver, reconciler, Zot, and PostgreSQL pods Running.
- With the port-forward up, `mas-ctl directory publish` of one OASF record exits 0, and `mas-ctl directory search` with a query that matches that record exits 0 and prints the record.

## Out of scope

- An OASF exporter for mas-lab manifests.
- Runtime discovery from agents.
- Moving mas-lab into `os-cae`.
- SPIRE, the oidc-gateway, or a Route.
- Signing records.
- Changing the mas-lab backend Deployment.

<!--
  Copyright (c) 2026 Cisco Systems, Inc. and its affiliates
  SPDX-License-Identifier: Apache-2.0
-->
# AGNTCY Directory on iofa-infra-rtp

The Directory runs in the same OpenShift project as mas-lab, `iofa-infra-rtp`.
There is no Route. Authentication and SPIRE are off. From a laptop, use
`oc port-forward`.

The chart lives in the agntcy/dir checkout. This directory holds the tenant
overlay and the OASF records for the maternal risk agents. The PostgreSQL
password is not in git.

The cluster rejects `ghcr.io` images (`SignatureValidationFailed`) and
`standard-csi` cannot provision volumes here. The overlay publishes images
from `containers.cisco.com/tgameste/healthcare-ai` and uses the `cbs` storage
class. The project storage quota is 2Gi of `cbs`, so PostgreSQL and Zot
each request 1Gi. PostgreSQL uses SCRAM-SHA-256
(`POSTGRESQL_PGHBA_AUTH_METHOD=scram-sha-256`). The studio Control Panel
reads indexed records with `SearchRecords` on port 8888. The HTTP catalog on
port 8889 lists the embedded skill guide and does not list these OASF records.

## Images

Apiserver and reconciler are built from the dir checkout for `linux/amd64`
and pushed before install. PostgreSQL and Zot are the mirrored images already
in that registry. `values-iofa-infra-rtp.yaml` names the tags.

```bash
# from the agntcy/dir checkout, context is the repo root
docker build --platform linux/amd64 -f server/Dockerfile --target production \
  -t containers.cisco.com/tgameste/healthcare-ai:dir-apiserver-cd723eb0 .
# The reconciler runtime stage is unnamed. Add " AS release" to that
# busybox line in a copy of the Dockerfile, then:
docker build --platform linux/amd64 -f /tmp/dir-reconciler.Dockerfile --target release \
  -t containers.cisco.com/tgameste/healthcare-ai:dir-reconciler-cd723eb0 .
```

## Install

From the agntcy/dir checkout, after the chart dependencies are built:

```bash
helm dependency build ./install/charts/dir/apiserver
helm dependency build ./install/charts/dir

test -n "$DIR_PG_PASSWORD"
helm upgrade --install dir-release ./install/charts/dir \
  --namespace iofa-infra-rtp \
  -f install/charts/dir/values-openshift.yaml \
  -f /Users/theodoregamester/code_dev/mas-lab/deploy/openshift/directory/values-iofa-infra-rtp.yaml \
  --set apiserver.postgresql.auth.password="$DIR_PG_PASSWORD" \
  --timeout 20m
```

`helm template` of that same command must show every volume claim with
`storageClassName: cbs`, every container image on `containers.cisco.com`,
and it must not render a Route or a ClusterSPIFFEID.

## Publish

`dirctl` must be on `PATH`.

```bash
oc port-forward svc/dir-release-apiserver 8888:8888 -n iofa-infra-rtp
for record in records/maternal-risk-*.json; do
  dirctl --server-addr localhost:8888 --auth-mode none push "$record"
done
dirctl --server-addr localhost:8888 --auth-mode none search --name 'maternal-risk*'
```

`directory publish` on `mas-ctl` accepts an OASF record and refuses a mas-lab
manifest. The records in `records/` are OASF 1.1.0.

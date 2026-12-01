# The optional updater helper (docs/help/server-updates.md): one-tap server
# updates for a Docker install, from the admin. Built by the release workflow
# as ghcr.io/<owner>/homeframe-updater and signed like the server image.
#
#   docker build -f deploy/updater/Dockerfile -t homeframe-updater .
#
# It holds the Docker socket, so it is kept small: Python's standard library
# (backend/homeframe/system/helper.py, the whole program), the Docker CLI with
# Compose, and cosign to check a release's signature before anything is pulled.
#
# Both bases are pinned by digest (the multi-arch index, so amd64 and arm64
# each get theirs): the image that holds the Docker socket is built from
# exactly these bytes, never from whatever a tag points at that day. The tag
# stays beside it for people. To move one: `docker buildx imagetools inspect
# <image>:<tag>`, take the top "Digest:", change both here, and run
# tools/updater-e2e/run.sh.
FROM ghcr.io/sigstore/cosign/cosign:v3.1.6@sha256:7d08ec40d6f6fd9ced81a498c367ee6d4dd90d73218f58a791f78661bdbef769 AS cosign

# 3.13.5 or later: tarfile's data filter carries the 2025 fixes the helper relies on.
FROM python:3.15.2-alpine3.24@sha256:0f9552bb28711333da16915ec146f5e6bb44a7fdac9ced15dc17c2e0206346dd
RUN apk add --no-cache docker-cli docker-cli-compose
COPY --from=cosign /ko-app/cosign /usr/local/bin/cosign
COPY backend/homeframe/system/helper.py /app/helper.py
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
# Root: the Docker socket and the data volume's owners need it. Nothing in it
# listens on a port.
ENTRYPOINT ["python", "-I", "/app/helper.py"]

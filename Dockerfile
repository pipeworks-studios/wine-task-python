# syntax=docker/dockerfile:1

# Copyright (c) 2026 Pipeworks Studios
# All rights reserved.

# Debian Bookworm's linux/amd64 manifest (not a moving tag).
ARG DEBIAN_IMAGE=docker.io/library/debian:bookworm-slim@sha256:311f7a192fd9a92b165a86b32fa3aae9005b11849bfb1db2d4fd784559ee464f

FROM ${DEBIAN_IMAGE} AS task-install

ARG TASK_VERSION=v3.42.1

# Same official installer approach as task-uv, pinned to an immutable revision.
# The installer verifies the release archive against Task's published checksums.
RUN set -eux; \
    test "$(dpkg --print-architecture)" = amd64; \
    case "$TASK_VERSION" in v3.*) ;; *) exit 1 ;; esac; \
    apt-get update; \
    apt-get install -y --no-install-recommends ca-certificates curl; \
    curl --location --fail --show-error --silent \
        https://raw.githubusercontent.com/go-task/task/8181352d54f256ff781c8699eec815d7ad01dac7/install-task.sh \
        -o /tmp/install-task.sh; \
    sh /tmp/install-task.sh -d -b /usr/local/bin "$TASK_VERSION"; \
    task --version

FROM ${DEBIAN_IMAGE}

LABEL org.opencontainers.image.title="wine-task-python" \
    org.opencontainers.image.description="Headless Windows x64 CI tools: Debian, Wine, Python and Task" \
    org.opencontainers.image.source="https://github.com/pipeworks-studios/wine-task-python"

RUN set -eux; \
    test "$(dpkg --print-architecture)" = amd64; \
    apt-get update; \
    apt-get install -y --no-install-recommends \
        ca-certificates python3 python-is-python3 tini wine wine64; \
    rm -rf /var/lib/apt/lists/*; \
    useradd --create-home --uid 1000 --user-group ci; \
    mkdir /workspace; \
    chown ci:ci /workspace; \
    python --version; \
    wine --version

COPY --from=task-install /usr/local/bin/task /usr/local/bin/task
COPY container-entrypoint.sh /usr/local/bin/container-entrypoint
RUN chmod 0755 /usr/local/bin/container-entrypoint

ENV WINEARCH=win64 \
    WINEDEBUG=-all \
    WINEDLLOVERRIDES=winemenubuilder.exe=d

USER ci
WORKDIR /workspace

ENTRYPOINT ["/usr/bin/tini", "-g", "--", "/usr/local/bin/container-entrypoint"]
CMD ["task", "--version"]

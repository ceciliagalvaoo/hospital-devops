FROM ubuntu:24.04

ARG TARGETARCH
ARG RUNNER_VERSION=
ARG RUNNER_UID=1000
ENV DEBIAN_FRONTEND=noninteractive

# The tools of YOUR runner image. GitHub-hosted runners have hundreds of tools; this image has only these.
RUN apt-get update && apt-get install -y --no-install-recommends \
      ca-certificates curl git jq unzip zip gnupg tree \
    && rm -rf /var/lib/apt/lists/*

# Docker CLI, Buildx and Compose. The Docker daemon is the HOST's, reached through a mounted socket.
RUN install -m 0755 -d /etc/apt/keyrings \
 && curl -fsSL https://download.docker.com/linux/ubuntu/gpg -o /etc/apt/keyrings/docker.asc \
 && echo "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/docker.asc] https://download.docker.com/linux/ubuntu noble stable" \
      > /etc/apt/sources.list.d/docker.list \
 && apt-get update \
 && apt-get install -y --no-install-recommends docker-ce-cli docker-buildx-plugin docker-compose-plugin \
 && rm -rf /var/lib/apt/lists/*

# The runner refuses to run as root, so it gets a user. Use your own UID so that the mounted work folder is writable.
RUN (userdel -r ubuntu 2>/dev/null || true) && useradd -m -s /bin/bash -u "${RUNNER_UID}" runner

# The runner application: download, extract and install its dependencies (the same steps as the native install)
WORKDIR /home/runner/actions-runner
RUN set -eux; \
    case "${TARGETARCH:-amd64}" in amd64) ARCH=x64 ;; arm64) ARCH=arm64 ;; *) echo "unsupported architecture" >&2; exit 1 ;; esac; \
    VERSION="${RUNNER_VERSION:-$(curl -fsSL https://api.github.com/repos/actions/runner/releases/latest | jq -r .tag_name | sed 's/^v//')}"; \
    echo "runner version: ${VERSION}"; \
    curl -fsSL -o runner.tar.gz "https://github.com/actions/runner/releases/download/v${VERSION}/actions-runner-linux-${ARCH}-${VERSION}.tar.gz"; \
    tar xzf runner.tar.gz; rm runner.tar.gz; \
    ./bin/installdependencies.sh; \
    chown -R runner:runner /home/runner

COPY --chown=runner:runner entrypoint.sh /home/runner/entrypoint.sh
RUN chmod +x /home/runner/entrypoint.sh

USER runner
ENTRYPOINT ["/home/runner/entrypoint.sh"]

# wine-task-python

A reusable Linux/amd64 build/tools image for Jenkins and other CI systems:

- Debian Bookworm slim, pinned by amd64 manifest digest
- Wine 8.0 from Debian (`wine` + `wine64`, Windows x64 only)
- Python 3.11 (`python` and `python3`), including the standard library
- [Task](https://taskfile.dev/) v3.42.1 in `/usr/local/bin`
- `tini` for signal forwarding and child reaping

No uv, virtual display, desktop, 32-bit Wine, winetricks, Mono/Gecko or Microsoft
redistributables are installed. This is a tools container, not a Jenkins agent
with Java or an inbound-agent service. ARM64 is not supported.

## Build

Following the sibling `task-uv` repository's Podman/Dockerfile conventions:

```sh
podman build --platform linux/amd64 -t localhost/wine-task-python:local .
```

Task uses the official checksum-verifying installer, pinned to a source commit.
An explicit Task v3 release can be selected at build time:

```sh
podman build --platform linux/amd64 --build-arg TASK_VERSION=v3.42.1 -t localhost/wine-task-python:local .
```

The Debian digest and Task version are pinned; Debian packages intentionally
come from Bookworm's update/security repositories at build time, so builds are
not byte-for-byte reproducible. Review and update the digest/tool pin regularly.
Only the Dockerfile and entrypoint are allowed into the build context.

## Verify

Requires host Python >=3.11 and a running Podman engine:

```sh
python tests/smoke.py --engine podman --image localhost/wine-task-python:local
```

Or, with Task installed on the host:

```sh
task verify
# Docker is also supported:
task verify ENGINE=docker
```

Tests cover Python/Task/Wine versions, arbitrary arguments, native and Windows
exit codes, prefix isolation/ownership, arbitrary UIDs, configurable settings,
SIGTERM forwarding, and cold-prefix Windows x64 `cmd.exe` execution with no
display or runtime network. Test containers have 2 CPUs, 2 GiB memory and no
swap. No proprietary application is required or tested by this repository.

## Use with a project

Mount a **writable Linux workspace** at `/workspace`. The default command prints
the Task version; supplied commands run directly, not through Wine:

```sh
podman run --rm localhost/wine-task-python:local python --version
podman run --rm -v "$PWD:/workspace" localhost/wine-task-python:local task --list-all
podman run --rm -v "$PWD:/workspace" localhost/wine-task-python:local wine /workspace/tools/Tool.exe --help
```

For shell syntax, pass a shell explicitly: `sh -c 'command1 && command2'`.
The entrypoint preserves argument boundaries and exit codes. Built-in `tini`
forwards signals to the command's process group; an extra `--init` is unnecessary.

The default user is `ci` (UID/GID 1000). Match the Linux workspace owner when
needed, for example `--user "$(id -u):$(id -g)"`. Arbitrary numeric UIDs are
supported without requiring a writable home directory. Mount permissions still
need to allow that UID to write the project, cache and output directories.

On PowerShell, bind-mount syntax is `-v "${PWD}:/workspace"`, but a Windows-backed
mount is **not** a supported working project/cache location for tools requiring
Linux filesystem semantics. Use storage inside the Linux VM instead. Jenkins
Linux workspaces already provide Linux storage; no Windows-to-Linux copy is
inherently required.

### Wine runtime settings

| Setting | Default |
| --- | --- |
| `WINEARCH` | `win64` (the supported architecture) |
| `WINEDEBUG` | `-all` |
| `WINEDLLOVERRIDES` | `winemenubuilder.exe=d` |
| `WINEPREFIX` | New, empty, runtime-user-owned directory per entrypoint invocation |
| `TMPDIR` | `/tmp` if unset; parent for the automatically created prefix |

Override settings with `-e NAME=value`. The prefix is created but **not**
initialized until Wine runs. No initialized root-owned prefix is baked in.
Automatic prefixes are disposable with the container. For a persistent container,
remove unused automatic prefixes after their commands finish.

An explicit `WINEPREFIX` must be an absolute, writable Linux directory owned by
the runtime UID. For several commands sharing a prefix, run them in one container
shell, or choose an explicit path isolated to that build:

```sh
podman run --rm --network=none \
  -v "$PWD:/workspace" \
  -e WINEPREFIX=/workspace/.ci/wine-build-unique-id \
  localhost/wine-task-python:local sh -c 'python --version && task build'
```

Replace the example ID with a unique build ID. Never concurrently share a Wine
prefix across builds; do not put it on Windows-backed or read-only storage.
`podman exec`/`docker exec` bypass the entrypoint, so set a suitable `WINEPREFIX`
explicitly for Wine commands started that way.

Headless command-line operation needs neither `DISPLAY` nor `WAYLAND_DISPLAY`.
A fresh 64-bit prefix may report missing `syswow64/rundll32.exe`; that message
alone does not establish a need for 32-bit packages. Debian's `wine` launcher
can also warn that `wine32` is missing; 32-bit execution is intentionally omitted.
Application compatibility still needs validation; this image makes no general
GUI or arbitrary Windows software compatibility guarantee.

## Public image scope

This repository/image contains only generic public tooling. Proprietary Windows
tools, plugins, licenses, projects, source assets and outputs must be synced or
mounted at runtime. Never add them, credentials or organization-specific
configuration to the Dockerfile/context. No such files are needed for smoke tests.

## Publishing

The workflow follows `task-uv`: after smoke tests, pushes to `main` (or manual
dispatch on `main`) publish:

```text
ghcr.io/pipeworks-studios/wine-task-python:latest
ghcr.io/pipeworks-studios/wine-task-python:sha-<commit>
```

Pull requests build/test only, without registry login or package-write permissions.
Publishing uses scoped job permissions and the repository `GITHUB_TOKEN`, not
personal credentials. OCI source metadata links the package to this repository;
the workflow also publishes build provenance.

**Nothing is published by a local build/test.** Review the workflow before pushing
to `main`, which enables publication. A repository/package administrator must
authorize any first publication, ensure organization package policy permits it,
and explicitly set/verify GHCR package visibility as **public**: workflows do not
change visibility, and a new GHCR package may initially be private. After that,
verify anonymous pulls before advertising the image as publicly available.

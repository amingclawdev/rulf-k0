# Rulf K0 Authoring Studio

This command-line kit runs a temporary K0 station in one local Linux
container. The original K0 preview files are in [package](package/README.md).
The studio has its own image and Compose project. It leaves the preview
workbench alone. See the [license and provenance](NOTICE.md).

[First handoff](FIRST-HANDOFF.md) | [Supervisor reference](SUPERVISOR.md)

## Start a session

Use a local Docker engine with the built-in builder, Docker Compose v2 with
`up --wait --wait-timeout`, a POSIX shell and either `sha256sum` or `shasum`. The exact
Python base for your Linux platform must already be available locally.
The ZIP includes the sources and omits Docker image layers.

Open the directory containing `request-template.json`, `README.md` and `rulf`. Leave the nested `package/` directory alone. If the inspection fails, stop. On an authorized online machine the operator may obtain the exact base with `docker pull python:3.12-slim@sha256:09f7da3bc104798d0afb40bc08d23ab2da20a76130cec1f2ef170848f5d85217` in advance, or transfer a trusted local copy of that image to the offline machine. Check it before starting.

```sh
docker image inspect python:3.12-slim@sha256:09f7da3bc104798d0afb40bc08d23ab2da20a76130cec1f2ef170848f5d85217 >/dev/null && \
  sh rulf start && \
  sh rulf author supervisor
```

Start verifies the kit checksums, builds with pulling disabled and waits up
to 20 minutes for the initial installation and checks. See `sh rulf logs`
and `sh rulf status` in a second terminal for progress. A healthy, matching studio stays in place with its original history. A start in an existing session does not create a clean station. If startup times out, check its status before proceeding.

## Keep your files outside the checkout

Use one terminal for this walkthrough. Prepare a new private workspace. Record its location so you can inspect your export after stopping. Choose a permanent, private parent directory if your system clears temporary files.

```sh
umask 077
WORK=$(mktemp -d "$HOME/rulf-session.XXXXXXXX") || exit 1
export WORK
printf 'Your working directory: %s\n' "$WORK"
```

## Work with the studio

Follow the [operator guide](builders/manual/START.md) and
[contract formats](builders/manual/FORMAT.md). The command takes the form
`sh rulf ROLE ACTION [ARGS...]`. Input is passed through unchanged without
a terminal. Keep working files outside this directory.

| Role | Container UID |
| --- | ---: |
| owner | 10100 |
| author | 10101 |
| reviewer | 10102 |
| analyst | 10103 |
| cases | 10104 |
| scribe | 10105 |
| publisher | 10106 |

The Docker operator is the trusted owner and can use every role. Keep
Docker access with the owner. Separate role IDs alone cannot establish
independent human review. The studio runs as UID 65534 with a read-only
root and a writable temporary directory. It has no network connection,
published port, Docker socket mount or shared host directory. The client
connects to `/tmp/client.sock` inside the container.

## Your first request

Read [Reading a receipt](builders/manual/START.md#reading-a-receipt).
The operator records the order. The author opens a carrier and saves
its `task` as C. A subsequent run has a different `id` called T. Each
`checkpoint.id` is CP for one hand-back. Refresh H with
`sh rulf author inspect "$C"` after each candidate change. Use `head`,
never `base`, for the next command.

Copy the [request template](request-template.json).

```sh
cp request-template.json "${WORK:?Set WORK first}/request.json"
```

Replace the descriptions, edit the port names and types as needed, and
keep the matching references in sync. The template illustrates the one
integer input and one Boolean output shape. It grants no permissions.
Keep the rule, process and step IDs from the local catalog. After the
owner records the word `first`, the author can submit the edited file
with `sh rulf author run user/entry.process.json first "$C" - < "$WORK/request.json"`.

Use `sh rulf owner receipt` to check command history. Scribes and case authors
cannot read it. A scribe can read a candidate with
`sh rulf scribe supervisor read PATH "$C"` and inspect its head.
Wait for the actual independent review and check each result before a
local publication. The declaration publication alone cannot be executed.
See [Work in two publications](builders/manual/START.md#work-in-two-publications).

## Save records before stopping

**Stopping the container discards the session**, including its in-memory
station and temporary records. Wait for a command to finish, then copy the
records to a fresh, private location. Review the copy before stopping.

```sh
umask 077
: "${WORK:?Set WORK to your private directory first}"
sh rulf owner export && \
  mkdir "$WORK/studio-export" && \
  docker compose -p rulf-k0-dp1-studio -f ./compose.yaml exec -T studio tar -C /tmp -cf - records > "$WORK/studio-export/records.tar" && \
  tar -xf "$WORK/studio-export/records.tar" -C "$WORK/studio-export"
```

Keep the copy private. It can contain inputs and review material. Open
`$WORK/studio-export/records/view-…/index.html` from the matching export for playback. The copy
is an evidence export. A subsequent start creates a fresh station.

```sh
sh rulf stop
```

## Check and reproduce the archive

`SHA256SUMS` covers all files except itself. `builders/manifest.sha256`
covers the authoring assets relative to `builders/`. The preview retains its
own manifest. Compare the ZIP digest against a trusted copy separately,
since these checksums are unsigned.

With Python 3.11 or newer, run `python3 -IBS ship.py` in the clean extracted
directory. This verifies the manifests and reproduces
`../rulf-k0-dp1-studio.rebuilt.zip` with the original archive paths, modes and fixed
timestamps. Docker is unnecessary for this step.

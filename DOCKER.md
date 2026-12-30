# Open K0 with Docker

[Illustrated tour](workbench/README.md) · [Start Workbench](#start-workbench) · [Follow a recursive call](BUILDERS.md#follow-a-recursive-call-in-workbench) · [Start Studio](#inspect-building-contracts) · [Troubleshooting](#troubleshooting)

Use **Workbench** to browse contracts and two demo tasks in a read-only browser view. Use **Studio** to build a rule at the command line. Each runs independently. The examples need no model account or API key.

## Get a complete copy

Download the [Contracts 1 RC 2 source ZIP](https://github.com/amingclawdev/rulf-k0/releases/download/v0.1.0-dp1.contracts.1-rc.2/rulf-k0-dp1-contracts.1-rc.2.zip) and its [SHA-256 file](https://github.com/amingclawdev/rulf-k0/releases/download/v0.1.0-dp1.contracts.1-rc.2/rulf-k0-dp1-contracts.1-rc.2.zip.sha256) into the same directory. The checksum applies to the named ZIP. GitHub’s automatic source archives are packaged separately.

Compare the digest against a separately trusted copy. In the download directory, check the ZIP before extracting it.

```sh
if command -v sha256sum >/dev/null 2>&1; then
  sha256sum -c rulf-k0-dp1-contracts.1-rc.2.zip.sha256
else
  shasum -a 256 -c rulf-k0-dp1-contracts.1-rc.2.zip.sha256
fi
```

**Stop if verification fails.** Extract the ZIP into a fresh directory and open a terminal in the folder containing `workbench/`, `kit/` and `SHA256SUMS`. Keep the older Pen Lab archive `rulf-k0-dp1.zip` for its experiment. It lacks the contract tree.

Alternatively, clone the release tag and keep this shell at the project root.

```sh
git clone --branch v0.1.0-dp1.contracts.1-rc.2 --single-branch https://github.com/amingclawdev/rulf-k0.git rulf-k0-preview && \
  cd rulf-k0-preview
```

Keep `workbench/` and `kit/` together from the same download. Check the files from the project root. The checksums are unsigned.

```sh
if command -v sha256sum >/dev/null 2>&1; then
  sha256sum -c SHA256SUMS
else
  shasum -a 256 -c SHA256SUMS
fi
```

**Stop if any check fails.** Verify the download or get a clean checkout before continuing.

## Prepare Docker once

**Upgrading from Builders 1 (b1)?** Both versions use port 7863. If b1 is running, stop it first in a separate terminal **inside the old `workbench/` directory**. This discards its temporary demo tasks.

```sh
docker compose -p rulf-dp1-workbench-b1 -f compose.yaml stop desk
```

Use a trusted local machine with a POSIX shell, Docker running Linux containers on ARM64 or AMD64, the built-in builder and Docker Compose v2 or later with `up --wait --wait-timeout`. Check that port **7863** is free for Workbench. Studio has no browser port.

```sh
docker version --format '{{.Server.Os}}/{{.Server.Arch}}'
docker compose version
docker image inspect --format '{{.Os}}/{{.Architecture}}' python:3.12-slim@sha256:09f7da3bc104798d0afb40bc08d23ab2da20a76130cec1f2ef170848f5d85217
```

The two platform strings should match. If the base image is missing, fetch this exact image on a permitted online machine, or transfer a trusted copy for your platform. Check it again before starting. Both launchers require a local image.

```sh
docker pull python:3.12-slim@sha256:09f7da3bc104798d0afb40bc08d23ab2da20a76130cec1f2ef170848f5d85217
```

## Start Workbench

Run from the root of the complete copy. The parentheses keep your terminal in that directory.

```sh
(cd workbench && sh start.sh)
```

Wait for the script to print **Open http://127.0.0.1:7863/**. Open [Workbench](http://127.0.0.1:7863/) on the same machine. The local links below work while the service is running. Docker's `healthy` status means the server answered its readiness check.

### Browse building contracts

Open [Contracts](http://127.0.0.1:7863/#contracts). **Kernel contracts**, **External contracts** and **Workspace** show a recorded Studio installation. Find the local demo library under **Demo examples**. The [tree guide](BUILDERS.md#find-a-contract) maps each section. Older `#builders` and `#rules` links still open in Contracts.

1. Compare the [`draw` step](http://127.0.0.1:7863/#builders/grow/draw) with the [screenshot](workbench/screens/07-grow.png). Choose **Open expand** to see how `grow` adds a layer. Follow **grow / draw** above the diagram to return.
2. Choose [`descend`](http://127.0.0.1:7863/#builders/grow/descend) in the **Step** menu and select **Enter recursive call**. The next `grow` opens at `check_request`.
3. Open [Process](http://127.0.0.1:7863/#builders/grow/descend/grow/check_request?view=contract) for the full declaration or [Evidence](http://127.0.0.1:7863/#builders/grow/descend/grow/check_request?view=evidence) for the recorded installation checks. **Verified** here applies to the installed `grow` process and its cases. See [how to read a passing result](BUILDERS.md#follow-a-recursive-call-in-workbench).

### Explore the demo tasks

All viewers share one simulated reader. To see why a successful check can leave a task waiting, follow these links.

1. In **Contracts → Demo examples → hello**, open [greet](http://127.0.0.1:7863/#contracts/hello/greet.rule.json). Read **Method · Python** and expand **Cases**.
2. In [Tasks](http://127.0.0.1:7863/#tasks), find **Welcome** under **History**. Under **Running**, open **Clock review** and expand `sumup`. The three checks passed, yet `confirm` is open.
3. In [Words → Clock review](http://127.0.0.1:7863/#words/clock), read the last sentence to learn whose decision is required.
4. Open [Tasks → All snapshots](http://127.0.0.1:7863/#tasks/snapshots). The two demo snapshots link to tasks and member reads. The eight initial Studio snapshot IDs have no task or member list in the recording.

For a closer look, use **Supervisor** at the top right. [The open checkpoint](http://127.0.0.1:7863/#supervisor/clock/task.checkpoint) gives the role `agent`. In the [Clock review snapshot](http://127.0.0.1:7863/#tasks/snapshots/clock), choose **Supervisor read** beside `holders.rule.json` to see who holds `#confirm`. K0 refused the other six reads. Choose **Inspect refusal** to see why.

To inspect the demo tasks from the terminal, run the bundled read-only probe.

```sh
(cd workbench && docker compose -p rulf-dp1-workbench-c1 -f compose.yaml exec -T desk python3 -IBS /opt/desk/probe.py)
```

### Stop Workbench

Run this command from the project root. The next start creates two fresh demo tasks with new IDs. The recorded Studio installation stays the same.

```sh
(cd workbench && docker compose -p rulf-dp1-workbench-c1 -f compose.yaml stop desk)
```

## Inspect building contracts

To inspect your own installation or try authoring, start **Studio** from the same project root. The initial verification can take several minutes. Keep Docker access with the local operator.

```sh
(cd kit && sh rulf start && sh rulf author supervisor)
```

Read the instruction on the returned card. Use [Studio's contract map](BUILDERS.md#find-the-contracts-on-your-station) to compare the installed processes, initial snapshots and verification receipt.

```sh
(cd kit && sh rulf author supervisor catalog)
(cd kit && sh rulf author supervisor snapshots)
(cd kit && sh rulf owner installation)
```

A healthy existing Studio keeps its previous session. Check its history before using it. Follow the [first handoff](kit/FIRST-HANDOFF.md) to propose a new rule.

### Stop Studio

To save your work, open `kit/` in a second terminal, [set WORK](kit/README.md#keep-your-files-outside-the-checkout) and [export and check the copy](kit/README.md#save-records-before-stopping). Run the stop command in your original terminal at the project root. Studio stores its work in memory and temporary files.

```sh
(cd kit && sh rulf stop)
```

## Troubleshooting

- **No Docker server or wrong platform.** Start the local engine in Linux container mode. Compare the server and base image platforms under [Prepare Docker once](#prepare-docker-once).
- **Still seeing Rules and Builders tabs?** Check that you have the [Contracts 1 RC 2 package](#get-a-complete-copy). [Stop the old Workbench](#prepare-docker-once), start this one and reload the page. Look for **Contracts**, **Tasks** and **Words**.
- **Missing files or unexpected package manifest.** Return to a fresh complete copy. Keep the checksums and the pinned base intact.
- **Port in use or startup timeout.** Inspect the existing service and logs before trying another start. Workbench waits up to 180 seconds for readiness after the build. Studio allows up to 20 minutes.
- **`snapshot_mismatch` on the clock task.** Keep the [refusal](workbench/screens/06-mismatch.png). A current library copy cannot establish what that task ran.

Use the commands for the tool you started. These commands leave both stations running.

```sh
(cd workbench && docker compose -p rulf-dp1-workbench-c1 -f compose.yaml ps -a)
(cd workbench && docker compose -p rulf-dp1-workbench-c1 -f compose.yaml logs desk)
```

```sh
(cd kit && sh rulf status)
(cd kit && sh rulf logs)
```

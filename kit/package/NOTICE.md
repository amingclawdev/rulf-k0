# Preview scope and provenance

Rulf K0 Developer Preview 1. The K0 source, examples, fixtures, tools and documentation in this directory are licensed under the [Apache License, Version 2.0](LICENSE). The protocol text is a draft. This package contains no base image or interpreter. No rights to marks are granted beyond the license terms.

- [Source identity](kernel/SOURCE.json) records the original development snapshot manifest digest, each of the 51 included runtime files and the synthetic packet digest. The runtime files include the SQLite schema. All are byte copies. This archive has a separate identity.
- The source snapshot was selected for its behavior on the included fixtures. The original site, private libraries and appointments, conversations, station history, Python executable and development environment are excluded. The demo host creates short-lived test appointments. No production credentials are needed.
- [The launcher](rulf), [local host](tools/station.py), [checker](tools/check_results.py) and example drivers are demonstration code. The host uses snapshot-specific K0 interfaces, including the checkpoint reader. Do not assume those interfaces are stable on another kernel.
- The input is synthetic. No participant model runs during the examples. This preview measures neither autonomous development nor language-model performance.
- `SHA256SUMS` covers every packaged file except itself. It can detect accidental changes when the manifest is intact. The checksum is unsigned. The package cannot establish its own origin.

Use an ordinary user account and a clean working directory. Keep local outputs separate from the extracted source. This host is intended for the bundled methods and fixtures only.

# Paused development handoff

Development was paused at the user's request on 2026-12-20.
The feature branch is `feature/exteragram-plugins` in
https://github.com/zDEBRYrp/AyuGramDesktop.

## Restore

Clone this repository recursively and check out the feature branch.
The source archive attached to the `development-handoff-20261220` release
contains additional local source copies, build scripts, test reports and patches.
Its manifest maps numbered archive roots to their original paths.
The feature bundle supplies the last 30 commits and requires their base history.
Published repository history remains available on GitHub.

Generated object files, compiler caches, downloaded toolchains, installed
libraries and Telegram sessions are excluded from the source archive.
Build dependencies must be restored before rebuilding.

## Verified state and remaining work

The last complete Python suite before the proxy credential change ran 753 tests
with four skips. Two focused tests passed after the credential change.
PackIt, LegacyGram, Chat Member Count and Th3ProxyTools have integration probes.
See EXTERAGRAM_DESKTOP_SUPPORT.md for limits of each integration.
Full plugin compatibility has not been achieved.
The native feature executable has not been built or validated.

Native dependencies require MSVC 14.51.36231. MSVC 14.44 failed to link
the prebuilt libjxl dependency. Configuration with 14.51 succeeded.
The PCH dependency build encountered LNK1102 (insufficient memory).
The final retry used one Ninja job. Windows pagefile relocation to D: was
configured but requires a restart. No restart was authorized.
The old `current-60bb9c6` PCH is incompatible with the earlier 14.44 compiler.

Local cmake submodule edits adapt library paths for the D: build layout.
They are preserved as patches in the release archive.
Six main-worktree submodules contain local file deletions, which were not
committed as feature changes. Their pinned commits remain in the repository.

## Public archive handling

Do not restore isolated test profiles into a real Telegram profile.
Keep proxy credentials and account sessions out of public release assets.
Installed AyuGram and its real session are outside cleanup scope.

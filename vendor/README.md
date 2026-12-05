# Pinned upstream source

`axeforge-v1.4.10.git.tar.gz` contains a pristine bare shallow Git repository,
not an already patched working tree. Original source:
https://github.com/IsSasoriDev/AxeForge, tag `v1.4.10`, commit
`e84c651c36a4b5f91c537577704245ded032592d`.

The upstream returned HTTP 404 on 2026-12-05. This cache was exported from the
same locally retained Git objects used by the earlier successful builds. A fresh
bare clone was checked with `git fsck --strict`; remotes, hooks and reflogs were
excluded. The original source and LICENSE are retained in the Git object tree.

The standard `scripts/prepare.sh` verifies SHA256 before extraction, checks Git
object integrity, clones the pinned tag locally and runs the existing `apply.py`
commit/clean-tree checks. No external upstream checkout is needed. Native tests
and production builds use this same path. Build provenance binds the cache bytes,
upstream commit/tree, generators and fully patched compiler inputs.

Cache SHA256:
`a0d963989250ac48cd881cba2874ae8beaa82d9fa66daeedbaf4b4ac636b9122`.

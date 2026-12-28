# Meridian

Meridian starts at [FreeCAD PR #31040](https://github.com/FreeCAD/FreeCAD/pull/31040) (`dbfbc8adbfd486129dbb7c64eeaa6ed0bae7f416`, TopoNaming v2). The FreeCAD changes are in the source tree. Each backup records a snapshot of the local build. The upstream contribution fork is [eldar158/FreeCAD](https://github.com/eldar158/FreeCAD).

## Linux build with OCCT Meridian

Install Git and [Pixi](https://pixi.sh/). Run these commands in a terminal. The build uses the repository's Pixi environment, including Clang, Ninja, FreeType and RapidJSON. It builds OCCT first and then FreeCAD.

```sh
git clone https://github.com/eldar158/FreeCAD_Meridian.git
cd FreeCAD_Meridian
pixi run python contrib/meridian/meridian.py build -j 4
pixi run python contrib/meridian/meridian.py run
```

Use fewer jobs if memory is limited. The first build downloads submodules and the [pinned revision](occt-revision) of [OCCT Meridian](https://github.com/eldar158/OCCT_Meridian). All build outputs and the private kernel installation stay under `build/meridian/<revision>/`. No system install is needed. Leave the bundled Pixi OCCT package in the environment for dependency resolution.

The Meridian build requires the pinned CMake package and all the OCCT libraries FreeCAD links. It checks the Part module with `ldd` after building and before each launch. Use `check` to repeat this check or `cmd` to run FreeCADCmd. Pass file names and command line options after `run` or `cmd`.

For a kernel update, change [occt-revision](occt-revision) to a full commit on the OCCT Meridian main branch and rerun the build. Each revision gets a separate directory. The Windows build predates this Linux workflow. A full Linux build and CAD validation are still pending. The integration used AI assistance.

## Changes in the December 28, 2026 build

| Area | Source |
| --- | --- |
| Assembly, Sketcher, links, Boolean selection and visibility | Original Meridian base through `6bbec4d1a5` |
| Configurable Hole profiles and two-sided drilling | [Hole guide](../../src/Mod/PartDesign/HoleShapes/README.md), through `9ce002fda2` |
| Boolean preview and deferred Body meshing | `f4ab1b33fd` and `cfdd32cbe3` |
| TopoNaming V2 references and edge recovery | `a2bd897299` through `d61fe8e820` |
| Recompute after an input changes on the second pass | `26f080bcaa` |
| Linked Part shape cache and retargeting | `e43399218b` |
| Background recompute, previews and Esc | [Threading rules](../../src/Doc/AsyncRecompute.dox) |
| Part Design preview until OK and skipping unchanged sketch rebuilds | `59db2faf52` and `d2a12213cc` |
| Missing boundary curve crash fix and mirrored conical faces | [OCCT Meridian](https://github.com/eldar158/OCCT_Meridian) |

F5, document rebuilds and single-feature previews run eligible steps on the recompute worker. GUI-dependent features stay on the main thread. Keep `EnableAsyncRecompute` and `CanAbortRecompute` enabled under `BaseApp/Preferences/Document`. Turning off `EnableAsyncRecompute` puts these steps back on the calling thread. Escape requests cancellation at a safe point. Some native operations can finish before they check the request.

This replaces the earlier [progress backport](https://github.com/FreeCAD/FreeCAD/pull/35069). Revert the background recompute commit and rebuild to return to the previous version with the linked Part cache fix.

The installed Windows build was linked incrementally and still reports the original base revision. This repository holds the source for rebuilding. It excludes local CAD projects, build products and user profiles. The background recompute changes and backup preparation used AI assistance.

## Alternative recovery from upstream OCCT 8.0.1

OCCT Meridian already contains these changes. Only use the following patches when restoring from unmodified upstream sources. This manual method uses the standard FreeCAD configuration without `MERIDIAN_OCCT`.

The Windows build uses OCCT 8.0.1 with private TKFillet and TKShHealing libraries. The [TKFillet patch](occt-8.0.1/tkfillet.patch) contains the local chamfer and fillet changes. The [TKShHealing patch](occt-8.0.1/tkshhealing-1705.patch) backports [OCCT #1705](https://github.com/Open-Cascade-SAS/OCCT/pull/1705) for mirrored conical faces in UnifySameDomain. Apply both once to a clean checkout from the FreeCAD repository root in Git Bash or a POSIX shell.

```sh
git clone --branch V8_0_1 --single-branch https://github.com/Open-Cascade-SAS/OCCT.git ../OCCT-meridian
git -C ../OCCT-meridian rev-parse HEAD
git -C ../OCCT-meridian apply --check "$PWD/contrib/meridian/occt-8.0.1/tkfillet.patch"
git -C ../OCCT-meridian apply "$PWD/contrib/meridian/occt-8.0.1/tkfillet.patch"
git -C ../OCCT-meridian apply --check "$PWD/contrib/meridian/occt-8.0.1/tkshhealing-1705.patch"
git -C ../OCCT-meridian apply "$PWD/contrib/meridian/occt-8.0.1/tkshhealing-1705.patch"
```

The expected base is `b8f597c677811d1f9f4d8a97f5ae2825c0353a42`. Build and install OCCT in its own prefix. Follow the [FreeCAD build instructions](../../README.md) with `OpenCASCADE_DIR` pointing to the installed OCCT CMake configuration. Use the same libraries at runtime. Rebuild the FreeCAD modules together because the progress indicator layout changed.

The patch was applied to the 8.0.1 sources and the 16 affected files were compared with the local kernel sources, ignoring line endings. The installed build passed automated Esc confirmation, continuation, and subsequent recompute checks. A full clean build from this repository remains unverified.

## Original OCCT 8.1 development series

The [original series](occt) contains 16 commits in six mailboxes, one per PR. It targets a separate OCCT development revision. Use a fresh checkout for this alternative and keep it separate from the 8.0.1 patch.

From the FreeCAD repository root, use Git Bash or a POSIX shell with a fresh sibling directory for OCCT.

```sh
git clone https://github.com/Open-Cascade-SAS/OCCT.git ../OCCT-meridian
git -C ../OCCT-meridian switch -c meridian 89ed87794fbbb6c065b3e905a2f4323cc73bd9b7
git -C ../OCCT-meridian am "$PWD"/contrib/meridian/occt/*.patch
git -C ../OCCT-meridian rev-parse 'HEAD^{tree}'
```

The expected tree is `73ac6b3947a89b87219caf3a00a557aa521ead1e`. The OCCT base is 8.1.0 dev1.
Build and install that OCCT checkout into a separate prefix using the [OCCT build instructions](https://github.com/Open-Cascade-SAS/OCCT/tree/89ed87794fbbb6c065b3e905a2f4323cc73bd9b7). Configure a fresh FreeCAD build with `-DOpenCASCADE_DIR=<directory containing OpenCASCADEConfig.cmake>` from that installation. Check the OpenCASCADE include and library directories in CMake's output. At runtime, use the matching shared libraries. FreeCAD does not apply the patches or rebuild OCCT automatically.

## Included revisions

| Project | Pull request | Original head |
| --- | --- | --- |
| FreeCAD | [#34602](https://github.com/FreeCAD/FreeCAD/pull/34602) | `b8dc822c5c` |
| FreeCAD | [#34671](https://github.com/FreeCAD/FreeCAD/pull/34671) | `59a6814fad` |
| FreeCAD | [#34672](https://github.com/FreeCAD/FreeCAD/pull/34672) | `84c17bcb54` |
| FreeCAD | [#34721](https://github.com/FreeCAD/FreeCAD/pull/34721) | `a24ef2598a` |
| FreeCAD | [#34737](https://github.com/FreeCAD/FreeCAD/pull/34737) | `add1b0a08e` |
| FreeCAD | [#34982](https://github.com/FreeCAD/FreeCAD/pull/34982) | `c37a449e14` |
| OCCT | [#1809](https://github.com/Open-Cascade-SAS/OCCT/pull/1809) | `6f91b570d` |
| OCCT | [#1823](https://github.com/Open-Cascade-SAS/OCCT/pull/1823) | `be1444896` |
| OCCT | [#1825](https://github.com/Open-Cascade-SAS/OCCT/pull/1825) | `4bbcadea3` |
| OCCT | [#1828](https://github.com/Open-Cascade-SAS/OCCT/pull/1828) | `2c14cf082` |
| OCCT | [#1833](https://github.com/Open-Cascade-SAS/OCCT/pull/1833) | `7bec2d752` |
| OCCT | [#1855](https://github.com/Open-Cascade-SAS/OCCT/pull/1855) | `f1ab50b02` |

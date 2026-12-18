# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Purpose

Command-line tool that converts CharPad and SpritePad project files into artifacts (e.g. binary data, source includes) that can be consumed by build pipelines.

## Project status

Written in Turbo Pasthon (`pasthon/`), ported from a Nim version (#91; the Nim code is in the git history up to the commit that removed it, 2026-12-17). `pasthon/Batchpad.pst` runs the command line: options in `CommandLine.pst` (design in `docs/cli.md`), commands in `Cli.pst`, formats picked in `Projects.pst`, with `Settings.pst` (`--set`), `Info.pst` and `InOut.pst` (reading and writing files). The commands: `info`, `convert`, `bin` (raw binary parts, `RawBin.pst`), `asm` (assembler source, `AsmOut.pst`, on the blocks of `Listing.pst`), `c` (C source for oscar64, `COut.pst`), `png`, `bmp` and `gif` (previews: `Preview.pst` draws, `Image.pst` writes PNG, BMP and GIF, `Palettes.pst` holds the palettes), `fromimage` (BMP or PNG into chars and map, tiles or sprites, `FromPicture.pst`, #72, #76), `stats` (usage text, `Stats.pst`), `import` (raw binary parts into a project, `RawImport.pst`) and `inject` (sprites and background into a SEUCK `.I`, `injectSeuck` in `Seuck.pst`, #86).

Formats: `Ctm.pst` holds the CharPad project model and the CTM V1 to V9 readers and writers (#6-#23). `Ctt.pst` reads and writes CharPad C16 `.ctt` V8 and V9 as CharPad projects with TED colours (`Project.ted`; #40, #79). `Spd.pst` holds the SpritePad project model and the SPD V1 to V5, headerless 1.8 (version 0) and `.spr` + `.spr.inf` (also Sprite Painter 1.2, #24) readers and writers (#26-#39). `Spm.pst`: Spritemate `.spm` as sprite projects (#64). `Tmd.pst`: Tilemedo `.tmd` as CharPad projects (#80; trigger map in `Project.triggers`). `Petmate.pst`: Petmate `.petmate` screens as CharPad projects (#65; `Project.cellColours`, `Project.screen`). `Seuck.pst`: SEUCK `.A` sprites and `.B` backgrounds, also from `.P00` containers and the "save all data" `.I` (#56, #57, #83). `Tiled.pst` and `TiledWrite.pst` read and write Tiled maps (TMX and JSON, #66), `TiledBin.pst` makes their binary parts and converts them to and from CharPad maps (`withMap`, `fromProject`; #74, #75). zlib and gzip (Tiled layers, PNG) are Pasthon's own `Zlib`, so the binary needs only libc. `Binio.pst` reads and writes bytes. `README.md` holds the purpose and the format version tables — update this file as the project takes shape.

Tests are in `pasthon/tests/`, a file per unit or format (`CtmTest.pst`, `SpdTest.pst`, `CliTest.pst`, `AsmTest.pst`, ...). `pasthon/tests/compare.py` runs every command on every test file (and damaged copies of them) and compares each run with the output recorded in `pasthon/tests/expected.txt.gz`; that recording was made when the port agreed with the Nim version on every run.

## Priorities

Formats written by the releases currently on itch.io (subchristsoftware.itch.io) matter most: CTM V9 (CharPad C64 Pro 3.6+), CTM V7 (CharPad Free 2.86) and SPD V5 (SpritePad C64 Pro). The formats of the last free SpritePads matter as much: SPD V1 (2.0 Beta 1) and SPD V2 (2.3.0 Preview). Older versions come after these, including `.spr` + `.spr.inf` (1.5, 1.7) and headerless `.spd` (1.8, 1.8.1).

## Issue tracking

Issues live in `ISSUES.md` (format described at its top). When finishing work on an issue, move it to "Closed"; when adding one, use the next free number and bump it.

## Toolchain

- Turbo Pasthon, a commit newer than its latest release: `PASTHON_REF` in `.github/workflows/release.yml` names the one the releases are built with. Build and test with a pst of that commit (a checkout of turbo_pasthon at `PASTHON_REF`, `scripts/bootstrap.sh`), not `~/dev/turbo_pasthon/build/pst`: Pasthon master renamed much of std and lib for v0.13 (its #236, #228, #234), which the port doesn't follow yet. Move to v0.13 once it is tagged, with its `tools/Rename.pst` and `docs/renames-v0.13.md`. Problems with Pasthon itself go in `~/dev/turbo_pasthon/docs/issues.md`.
- Project is opened in IntelliJ IDEA (`.idea/`).

## Commands

```sh
PST=path/to/turbo_pasthon-at-PASTHON_REF/build/pst   # see Toolchain
$PST release pasthon/Batchpad.pst -o bin/batchpad-pst   # pst build makes a debug build
$PST release pasthon/Batchpad.pst --target windows -o bin/batchpad.exe
$PST test pasthon/tests                     # unit tests; CliTest forks, so Linux only
$PST test pasthon/tests/CtmTest.pst         # one file (--filter TEXT for some tests)
$PST fmt pasthon                            # format
pasthon/tests/compare.py                    # every command on every test file, against the recorded output
pasthon/tests/compare.py --record           # record it again, once a change in output is checked
wineserver -p; pasthon/tests/compare.py --memory 0 --pst WRAPPER   # the .exe, WRAPPER runs `wine batchpad.exe "$@"`
pasthon/tests/assemble.py      # asm output through 64tass, ACME, ca65, KickAssembler (KICKASS_JAR); C through oscar64
# AsmTest and CTest run 64tass, acme, ca65 when on the PATH, KickAssembler when KICKASS_JAR names its jar, and oscar64 when on the PATH
```

## Releases

`.github/workflows/release.yml` builds the Pasthon compiler at `PASTHON_REF`, tests, builds the Linux and Windows binaries (both on Linux), runs the `.exe` on Windows, and publishes `batchpad-linux.tar.gz` and `batchpad-windows.zip` to a GitHub release when a `v*` tag is pushed. The README download links use these names. There is no macOS build (dropped 2026-12-16).

## Layout

- The units are in `pasthon/`, the entry point is `pasthon/Batchpad.pst`; tests in `pasthon/tests/` (`XTest.pst`), run in their own folder, so they open `../../tests/files/...`. Tests build their input bytes themselves: they must never need `software/` or other commercial downloads. Work on a format version includes making a few small test files for it ourselves, in `tests/files/<format><version>/` with a README saying what they hold (e.g. `tests/files/ctm1/`, `tests/files/ctm2/`, `tests/files/ctm3/`, `tests/files/ctm4/`, `tests/files/ctm5/`, `tests/files/ctm6/`, `tests/files/ctm7/`, `tests/files/ctm8/`, `tests/files/ctm9/`, `tests/files/ctt8/`, `tests/files/ctt9/`, `tests/files/spd0/`, `tests/files/spd1/`, `tests/files/spd2/`, `tests/files/spd3/`, `tests/files/spd4/`, `tests/files/spd5/`, `tests/files/spr/`, `tests/files/spm/`, `tests/files/tmd/`, `tests/files/petmate/`, `tests/files/tiled/`, `tests/files/seuck/`, `tests/files/bmp/`, `tests/files/png/`).
- `docs/spritepad.md`: SpritePad formats: 1.x `.spr`+`.inf`, headerless 1.8 `.spd`, SPD V1-V5.
- `docs/cli.md`: the command line design (#55).
- `docs/tiled.md`: Tiled maps: what we read, tile numbers, parts (#66).
- `docs/import-export.md`: every import/export format of the current CharPad, SpritePad and Glaze releases, and which we support.
- `docs/charpad.md`: CTM V1-V9 format (from CharPad's official specs, checked against all bundled samples) and lessons from earlier projects; `docs/reference/` holds the Python scripts they came from.
- `software/` (untracked, ~100 MB): every CharPad (also C16 Pro) and SpritePad release found, Tilemedo, and the original SEUCK disks (4 sample games), as zip/rar. They hold the official spec HTML (`Help/File Format - *.htm`) and ~1500 distinct sample `.ctm`/`.spd` files plus ~800 `.ctt`, a good test corpus. Extract to a scratch dir; don't commit.

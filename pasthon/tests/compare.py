#!/usr/bin/env python3
"""Runs the Nim batchpad and the Pasthon port on the same input and reports every
difference in output, written files, messages and exit code.

    pasthon/tests/compare.py [--only TEXT] [--mutations N] [FILE ...]

With --expected it runs only the port, and compares a digest of each run with the one
recorded in pasthon/tests/expected.txt.gz (by --record, when the port agreed with Nim).

Without files it takes the projects in tests/files and some bigger generated ones. Each is
also tried with bytes changed and cut short; the changes are the same on every run."""
import argparse, collections, gzip, hashlib, concurrent.futures, pathlib, random, re, shutil, subprocess, sys, tempfile
import xml.etree.ElementTree as ET

ROOT = pathlib.Path(__file__).resolve().parents[2]
CTM_SETTINGS = [
    [], ["tiles=off"], ["flexi-grid=2,1"], ["flexi-grid=2,1", "tiles=off"], ["key-map=5"],
    ["bg3=7"], ["colour=12"], ["mode=hires"], ["mode=multicolour"], ["mode=ecm"],
    ["mode=multicolour-bitmap"], ["colouring=project"], ["colouring=tile"],
    ["colouring=char"], ["colouring=tile", "mode=hires-bitmap", "tiles=off"],
    ["flexi-grid=off"], ["flexi-grid=0,9"], ["flexi-grid=1"], ["colour=16"], ["bg0=x"],
    ["mode=none"], ["nothing=1"], ["key-map"], ["tiles=on"], ["screen=0"], ["screen=x"],
]
SPD_SETTINGS = [
    [], ["tiles=off"], ["bg=3", "mc1=4", "mc2=5"], ["sprite-overlay=3"], ["tile-overlay=-2"],
    ["sprite-overlay=1", "tile-overlay=1"], ["bg=16"], ["sprite-overlay=40000"], ["colour=1"],
]
CTM_PARTS = ["chars", "char-attribs", "char-attribs-l2", "char-materials", "tiles", "tile-attribs",
             "tile-attribs-l2", "tile-tags", "map", "submaps", "colour-map", "triggers", "sprites"]
SPD_PARTS = ["sprites", "sprite-attribs", "tiles", "tile-attribs", "tile-tags", "sprite-anims",
             "tile-anims", "map"]
SPLIT = {"tiles", "map", "submaps"}
ASM_CTM = [*CTM_PARTS[:-1], "tile-names", "tile-events"]
ASM_SPD = [*SPD_PARTS[:-1], "tile-names"]
TILED_PARTS = ["map", "map-lo", "map-flags", "tile-tags", "tile-names", "objects", "map:ground", "map:ground-lo",
               "map-flags:ground", "objects:enemies", "objects:things", "map:nothing", "chars"]

def v4(rnd, chars, tiles, width, height, shapes, colours):
    """A CTM V4 coloured per tile cell, which makes copies of chars."""
    rows = [bytes(rnd.randrange(256) for _ in range(8)) for _ in range(shapes)]
    cells = tiles * width * height
    return (b"CTM\x04" + bytes([0, 1, 2, 3, 2, 1]) + (chars - 1).to_bytes(2, "little")
            + bytes([tiles - 1, width, height]) + (40).to_bytes(2, "little") + (25).to_bytes(2, "little")
            + bytes(5) + b"".join(rnd.choice(rows) for _ in range(chars))
            + bytes(rnd.randrange(256) for _ in range(chars))
            + b"".join(rnd.randrange(chars).to_bytes(2, "little") for _ in range(cells))
            + bytes(rnd.randrange(colours) for _ in range(cells))
            + bytes(rnd.randrange(tiles) for _ in range(1000)))


def v9(rnd, mode, colouring, chars, tiles, width, height):
    """A CTM V9 with more tiles and chars than the old versions hold, and long names."""
    def block(n, data):
        return bytes([0xDA, 0xB0 + n]) + data

    def some(n, top=256):
        return bytes(rnd.randrange(top) for _ in range(n))

    def words(n, top):
        return b"".join(rnd.randrange(top).to_bytes(2, "little") for _ in range(n))
    per = [1, 1, 1, 2, 3][mode]
    parts = [(chars - 1).to_bytes(2, "little") + some(chars * 8), some(chars, 20)]
    if colouring == 2:
        parts.append(some(chars * per, 16))
    parts.append((tiles - 1).to_bytes(2, "little") + bytes([width, height]) + words(tiles * width * height, chars))
    if colouring == 1:
        parts.append(some(tiles * per, 16))
    parts += [some(tiles, 3), b"".join(bytes(rnd.randrange(1, 256) for _ in range(rnd.randrange(40))) + b"\0"
                                       for _ in range(tiles))]
    parts.append((60).to_bytes(2, "little") + (30).to_bytes(2, "little") + words(1800, tiles))
    return (b"CTM\x09" + bytes([mode, colouring, 0x31, 20, 0, 10, 0, 0x81, 1, 2, 3, 4, 5, 6, 7])
            + b"".join(block(n, d) for n, d in enumerate(parts)))


def generated(rnd, folder):
    made = {
        "v4-copies": v4(rnd, 200, 100, 4, 4, 150, 256), "v4-shapes": v4(rnd, 600, 256, 5, 4, 600, 4),
        "v4-wide": v4(rnd, 300, 40, 6, 5, 100, 256), "v4-small": v4(rnd, 90, 12, 3, 2, 90, 256),
        "v9-small": v9(rnd, 1, 1, 250, 200, 4, 4),
    }
    for mode in range(5):
        for colouring in range(3):
            made[f"v9-{mode}-{colouring}"] = v9(rnd, mode, colouring, 400, 300, 3, 2)
    for name, data in made.items():
        path = folder / f"{name}.ctm"
        path.write_bytes(data)
        yield path


def sets(settings):
    return [a for s in settings for a in ("--set", s)]


def bin_jobs(path, parts):
    for part in parts:
        yield ["bin", path, f"{part}=-"]
        yield ["bin", "--load-address", "$c000", path, f"{part}=a.bin@0x801", "nonsense"]
        if part in SPLIT or part.endswith("anims"):
            for cells in ("12", "16", "word"):
                yield ["bin", "--cells", cells, path, f"{part}=-"]
                yield ["bin", "--cells", cells, "--load-address", "4096", path,
                       f"{part}-lo=lo.bin", f"{part}-hi=hi.bin@$2000"]
    yield ["bin", path, f"{parts[0]}=a.bin", f"{parts[0]}=a.bin"]
    yield ["bin", path, f"{parts[0]}=a.bin", "nothing=b.bin"]


def jobs(path, every):
    """The command lines to try on `path`: all of them, or a few for a changed copy."""
    name = path.name
    path = str(path)
    yield ["info", path]
    yield ["info", "--json", path]
    if name.endswith((".tmx", ".tmj", ".json")):
        yield from tiled_jobs(path, every)
    elif name.endswith((".png", ".bmp")):
        yield from fromimage_jobs(path, every)
    elif name.lower().endswith((".petmate", ".tmd", ".ctt", ".b", ".spm", ".a", ".i", ".p00")):
        yield from other_jobs(path, every)
    elif name.endswith(".ctm"):
        for version in range(0, 11):
            for settings in CTM_SETTINGS if every else [[], ["tiles=off"]]:
                yield ["convert", "--to", f"ctm{version}", *sets(settings), path, "-"]
            if every:
                yield ["convert", "--strict", "--to", f"ctm{version}", path, "-"]
                yield ["convert", "--quiet", "--to", f"ctm{version}", path, "-"]
        yield ["convert", path, "out.spd"]
        if every:
            yield from other_jobs(path, every)
        else:
            yield from source_jobs(path, ASM_CTM, every)
            yield ["convert", path, "out.tmx"]
        yield ["stats", path]
        yield ["stats", "--of", "tiles", "--eol", "crlf", "-o", "stats.txt", path]
        if every:
            yield from bin_jobs(path, CTM_PARTS)
            for mode in ("hires-bitmap", "multicolour-bitmap", "hires"):
                for colouring in ("char", "tile", "project"):
                    some = sets([f"mode={mode}", f"colouring={colouring}"])
                    for part in ("char-attribs", "char-attribs-l2", "tile-attribs", "tile-attribs-l2", "colour-map"):
                        yield ["bin", *some, path, f"{part}=-"]
            for area in ("1,0,2,2", "0,0,99,99", "-1,0,1,1", "1,2,3", "0,1,3,1"):
                for part in ("map", "colour-map", "submaps", "chars"):
                    yield ["bin", "--area", area, path, f"{part}=-"]
            for grid in ("2,1", "3,2", "1,1", "99,1"):
                some = sets([f"flexi-grid={grid}"])
                for target in ("s.bin", "s{y}-{x}.bin", "s{x}.bin", "s{y}.bin@$4000"):
                    yield ["bin", *some, path, f"submaps={target}"]
                yield ["info", path]
                yield ["bin", "--cells", "16", *some, path, "submaps-lo=l{y}{x}", "submaps-hi=h{y}{x}"]
            yield ["stats", "--set", "tiles=off", path]
            yield ["stats", "--of", "tiles", "--set", "tiles=off", path]
    else:
        for target in [f"spd{v}" for v in range(0, 7)] + ["spr", "spr12"]:
            for settings in SPD_SETTINGS if every else [[]]:
                yield ["convert", "--to", target, *sets(settings), path, "out.x"]
            yield ["convert", "--strict", "--to", target, path, "out.x"]
        yield ["convert", path, "out.ctm"]
        yield ["convert", path, "out.spd"]
        yield ["convert", path, "out.spr"]
        yield ["convert", path, "out.txt"]
        if every:
            yield from other_jobs(path, every)
        else:
            yield from picture_jobs(path, every)
            yield from source_jobs(path, ASM_SPD, every)
        yield ["stats", path]
        if every:
            yield from bin_jobs(path, SPD_PARTS)
            for style in ("spritepad", "seuck", "blank"):
                yield ["bin", "--sprite-attribs", style, path, "sprites=-"]


def source_jobs(path, parts, every):
    """Assembler and C source."""
    for dialect in ("64tass", "acme", "kickass", "ca65"):
        yield ["asm", "--dialect", dialect, path]
        yield ["asm", "--dialect", dialect, "--segment", "DATA", "--prefix", "p_", "-o", "a.asm", path]
    yield ["c", path]
    yield ["c", "--header", "o.h", "-o", "o.c", path]
    if not every:
        return
    for part in parts:
        for cells in ("8", "12", "16", "word"):
            yield ["asm", "--cells", cells, "--parts", part, path]
            yield ["c", "--cells", cells, "--parts", part, path]
            for command in ("asm", "c"):
                yield [command, "--cells", cells, "--parts", part, "--org", f"{part}=$2000", "--prefix", "x_", path]
        yield ["c", "--header", "o.h", "-o", "o.c", "--parts", part, "--org", f"{part}=0xfffe", path]
        yield ["asm", "--parts", f"{part},{part}", path]
    for style in ("normal", "alt"):
        for command, stubs in (("asm", "--no-event-stubs"), ("c", "--event-stubs")):
            yield [command, "--event-labels", style, "--parts", "tile-events", path]
            yield [command, "--event-labels", style, "--prefix", "q_", stubs, "--parts", "tile-events,tiles", path]
    for command in ("asm", "c"):
        for extra in (["--eol", "crlf"], ["--area", "1,0,2,2"], ["--area", "x"], ["--org", "map"], ["--org", "=1"],
                      ["--org", "nothing=1"], ["--org", "map=$4000", "--org", f"{parts[0]}=8192"], ["--prefix", "1a"],
                      ["--prefix", "a-"], ["--set", "flexi-grid=2,1", "--parts", "submaps"], ["--parts", "nothing"],
                      ["--set", "flexi-grid=2,1", "--parts", "submaps,map", "--cells", "16", "--org", "submaps=$3000"],
                      ["--sprite-attribs", "seuck"], ["--set", "mode=hires-bitmap", "--set", "colouring=char"],
                      ["--set", "mode=ecm", "--set", "colouring=tile"], ["--set", "tiles=off"], ["--set", "x=1"]):
            yield [command, *extra, path]
    yield ["c", "--header", "o.h", path]
    yield ["c", "--header", "o.c", "-o", "o.c", path]


def tiled_jobs(path, every):
    for target in ("tmx", "tiled-json", "ctm9", "seuck-a", "spd5", "spm") if every else ("tmx", "tiled-json"):
        yield ["convert", "--to", target, path, "out.x"]
    bases = [str(ROOT / "tests/files" / b) for b in ("ctm9", "ctm7", "tmd", "petmate")]
    bases = [str(sorted(p for p in pathlib.Path(b).iterdir() if p.suffix != ".md")[0]) for b in bases]
    for base in bases if every else bases[:1]:
        yield ["convert", "--base", base, path, "out.ctm"]
    for part in TILED_PARTS:
        yield ["bin", path, f"{part}=-"]
    yield from source_jobs(path, TILED_PARTS, every)
    if not every:
        return
    yield ["convert", "--base", path, path, "out.ctm"]
    yield ["convert", "--strict", "--base", bases[0], path, "out.ctm"]
    yield ["convert", "--base", "/nowhere", path, "out.ctm"]
    for part in TILED_PARTS:
        for cells in ("12", "16", "word"):
            yield ["bin", "--cells", cells, path, f"{part}=-"]
        for s in (["empty-tile=300"], ["tileset=other"], ["tileset=tiles"], ["layer=ground"], ["layer=x"],
                  ["object-units=pixels"], ["object-units=pixels", "object-fields=hp, speed,,boss"], ["empty-tile=7"]):
            yield ["bin", *sets(s), path, f"{part}=-"]
            yield ["asm", *sets(s), "--parts", part, path]
        yield ["bin", "--area", "1,1,2,2", path, f"{part}=-"]
    for s in ("empty-tile=x", "empty-tile=65536", "object-units=x", "x=1", "x"):
        yield ["bin", "--set", s, path, "map=-"]
    for command in (["stats"], ["png"], ["gif", "--anim", "0"]):
        yield [command[0], *command[1:], path, *(["chars"] if command[0] == "png" else [])]
    for known in ("tmx", "tiled-json", "ctm"):
        yield ["info", "--input-format", known, path]


def picture_jobs(path, every):
    """Previews, for every kind of project."""
    for part in ("chars", "tiles", "map", "sprites") if every else ("chars", "tiles", "sprites"):
        for command in ("png", "bmp"):
            yield [command, "-o", "p.x", path, part]
        if every:
            yield ["png", "--columns", "3", "--scale", "2", path, part]
            yield ["bmp", "--columns", "5", "--scale", "3", path, part]
    if every:
        for mode in ("hires", "multicolour", "ecm", "hires-bitmap", "multicolour-bitmap"):
            for colouring in ("project", "tile", "char"):
                yield ["png", *sets([f"mode={mode}", f"colouring={colouring}"]), path, "tiles"]
                yield ["png", *sets([f"mode={mode}", f"colouring={colouring}", "tiles=off"]), path, "map"]
        for bad in (["--scale", "0"], ["--scale", "65"], ["--columns", "0"], ["--palette", "/nowhere"]):
            yield ["png", *bad, path, "chars"]
        yield ["png", path, "nothing"]
    for option in ("--anim", "--tile-anim"):
        for number in "0123" if every else "0":
            yield ["gif", option, number, "-o", "a.gif", path]
            if every:
                yield ["gif", option, number, "--scale", "3", "--tick", "7", path]
    if every:
        yield ["gif", path]
        yield ["gif", "--anim", "x", path]
        yield ["gif", "--anim", "0", "--tick", "0", path]


TARGETS = ["ctm9", "ctm7", "ctm5", "ctm3", "ctt8", "ctt9", "ctt7", "tmd", "petmate", "spm", "seuck-a", "seuck-b",
           "seuck-b-sideways", "spd5", "spd2", "spr", "spr12", "tmx", "tiled-json", "nothing"]
EXTENSIONS = ["ctm", "ctt", "tmd", "petmate", "spd", "spr", "spm", "a", "b", "tmx", "tmj", "txt"]
FORMATS = ["ctm", "ctt", "spd", "spm", "tmd", "petmate", "seuck-a", "seuck-b", "seuck-b-sideways", "seuck-i",
           "seuck-i-sprites"]


def other_jobs(path, every):
    """The other project formats: to every format, with and without settings."""
    isSprites = path.lower().endswith((".spd", ".spr", ".spm", ".a", ".i", ".p00"))
    yield from source_jobs(path, ASM_SPD if isSprites else ASM_CTM, every)
    if every:
        yield ["convert", "--base", path, path, "out.ctm"]
        yield ["convert", "--to", "tmx", path, "-"]
    for target in TARGETS:
        yield ["convert", "--to", target, path, "out.x"]
        if every:
            yield ["convert", "--strict", "--to", target, path, "out.x"]
            for s in (["tiles=off"], ["mode=ecm"], ["mode=multicolour-bitmap", "colouring=char"], ["bg=2"],
                      ["mode=multicolour", "colouring=tile"], ["screen=1"], ["screen=9"], ["colour=100"], ["key-map=12"]):
                yield ["convert", "--to", target, *sets(s), path, "out.x"]
    if every:
        for extension in EXTENSIONS:
            yield ["convert", path, f"out.{extension}"]
        for known in FORMATS:
            yield ["info", "--input-format", known, path]
            yield ["convert", "--input-format", known, "--to", "ctm9", path, "out.x"]
            yield ["convert", "--input-format", known, "--to", "spd5", path, "out.x"]
        for part in ("chars", "tiles", "map", "colour-map", "triggers", "sprites", "char-attribs"):
            yield ["bin", path, f"{part}=-"]
        yield ["stats", path]
    yield from picture_jobs(path, every)


def seuck_game(rnd, folder):
    """A .I file, bare and in a .P00."""
    body = b"B\0" + bytes(rnd.randrange(256) for _ in range(63226))
    for name, data in (("game.I", body), ("game.P00", b"C64File\0" + b"GAME.I".ljust(16, b"\0") + b"\0\0" + body),
                       ("other.P00", b"C64File\0" + b"OTHER.C".ljust(16, b"\0") + b"\0\0" + body[:99]),
                       ("plain.P00", b"C64File\0" + b"PLAIN".ljust(16, b" ") + b"\0\0" + body[:99])):
        path = folder / name
        path.write_bytes(data)
        yield path


def inject_jobs(games):
    files = ROOT / "tests/files"
    sprites = [str(files / "seuck/sprites.A"), str(files / "spd5") + "/" + sorted(p.name for p in (files / "spd5").glob("*.spd"))[0]]
    backs = [str(files / "seuck/background.B"), str(files / "ctt9/text-mc-tiles.ctt")]
    for game in map(str, games):
        yield ["inject", "-o", "g.I", game]
        for a in sprites + backs[:1]:
            yield ["inject", "-o", "g.I", "--sprites", a, game]
            yield ["inject", "--strict", "-o", "g.I", "--sprites", a, game]
        for b in backs + sprites[:1]:
            yield ["inject", "-o", "g.I", "--background", b, game]
        yield ["inject", "-o", "g.I", "--sprites", sprites[0], "--background", backs[0], game]


def fromimage_jobs(path, every):
    base = ["fromimage", "-o"]
    for modes in ("any", "hires", "multicolour"):
        yield [*base, "o.spd", "--sprites", modes, path]
    for mode in ("hires", "multicolour"):
        yield [*base, "o.ctm", "--set", f"mode={mode}", path]
    if not every:
        return
    for extra in (["--tiles", "2x2"], ["--tiles", "1X1"], ["--tiles", "3"], ["--tiles", "256x1"], ["--scale", "2"],
                  ["--scale", "0"], ["--palette", "/nowhere"], ["--to", "ctm7"], ["--to", "ctm4", "--strict"],
                  ["--to", "ctx"], ["--to", "x"], *(sets([s]) for s in ("bg0=3", "bg1=x", "mode=ecm", "mode=x", "bg3=1", "x")),
                  sets(["mode=multicolour", "bg1=2", "bg2=2"]), sets(["mode=multicolour", "bg2=1"])):
        yield [*base, "o.ctm", *extra, path]
        yield [*base, "o.spd", *extra, path]
    for s in (["bg=6"], ["mc1=1", "mc2=0"], ["mc2=99"], ["sprite-overlay=1"]):
        yield [*base, "o.spd", *sets(s), path]
    yield [*base, "o.png", path]
    yield ["info", path]


def import_jobs(rnd, folder):
    """`import` of generated parts that fit together, and of some that don't."""
    def part(name, size, top=256):
        path = folder / name
        path.write_bytes(bytes(rnd.randrange(top) for _ in range(size)))
        return str(path)
    chars, chars2 = part("chars", 320), part("chars2", 322)
    a40, a39 = part("a40", 40), part("a39", 39)
    cells, high, high12 = part("cells", 60, 40), part("high", 60, 2), part("high12", 30)
    words, odd, empty = part("words", 120, 2), part("odd", 61), part("empty", 0)
    tiles15 = part("tiles15", 15)
    sprites, sprites2 = part("sprites", 640), part("sprites2", 642)
    tiny = part("tiny", 1)
    attribs = [f"char-attribs={a40}"], [f"char-attribs-l2={a40}"], [f"tile-attribs={tiles15}"], \
        [f"tile-attribs-l2={tiles15}"], [f"tile-tags={tiles15}"], [f"char-attribs={a39}"], [f"tile-attribs={a39}"]
    ctm = [f"chars={chars}"]
    tiles = ["--tile-size", "2x2", f"tiles={cells}"]
    chosen = [
        ctm, [f"chars={chars2}"], [f"chars={empty}"], [f"chars={a39}"], ["--load-address", "none", f"chars={chars2}"],
        ["--load-address", "skip", f"chars={chars2}"], ["--load-address", "skip", f"chars={tiny}"], ctm + tiles,
        ctm + ["--tile-size", "2x2"], ctm + ["--map-size", "2x2"], ctm + [f"tiles={cells}"], ctm + [f"map={cells}"],
        ctm + ["--tile-size", "7x1", f"tiles={cells}"], ctm + ["--tile-size", "2", f"tiles={cells}"],
        ctm + ["--tile-size", "2x2", f"tiles={empty}"],
        ctm + tiles + ["--map-size", "10X6", f"map={cells}"], ctm + ["--map-size", "10x5", f"map={cells}"],
        ctm + ["--cells", "16", "--tile-size", "2x2", f"tiles-lo={cells}", f"tiles-hi={high}"],
        ctm + ["--cells", "12", "--tile-size", "2x2", f"tiles-lo={cells}", f"tiles-hi={high12}"],
        ctm + ["--cells", "12", "--tile-size", "2x2", f"tiles-lo={cells}", f"tiles-hi={high}"],
        ctm + ["--cells", "16", "--tile-size", "2x2", f"tiles-lo={cells}"],
        ctm + ["--cells", "8", "--tile-size", "2x2", f"tiles-lo={cells}"],
        ctm + ["--cells", "word", "--map-size", "6x10", f"map={words}"],
        ctm + ["--cells", "word", "--map-size", "6x10", f"map={odd}"],
        ctm + ctm, [f"map={cells}"], [], ["chars"], ctm + [f"sprites={sprites}"], ["chars=/nowhere"],
    ]
    for a in attribs:
        chosen += [ctm + a, ctm + tiles + a]
        for s in ("mode=hires-bitmap", "mode=multicolour-bitmap", "colouring=project", "colouring=tile"):
            chosen.append(ctm + tiles + a + sets([s]))
    chosen.append(ctm + tiles + attribs[0] + attribs[2] + attribs[4])
    chosen.append(ctm + sets(["mode=x"]))
    for args in chosen:
        for to in ("ctm9", "ctm7", "ctm4"):
            yield ["import", "--to", to, "-o", "out.ctm", *args]
        yield ["import", "-o", "out.ctm", *args]
    spd = [f"sprites={sprites}"]
    for args in [
        spd, [f"sprites={sprites2}"], [f"sprites={a39}"], spd + [f"sprite-attribs={tiny}"], spd + tiles,
        spd + tiles + [f"tile-attribs={tiles15}", f"tile-tags={tiles15}"], spd + [f"tile-tags={tiles15}"],
        spd + ["--tile-size", "2x2"], spd + sets(["bg=1", "sprite-overlay=4"]), spd + sets(["x"]), [f"tile-tags={tiles15}"],
        *[spd + ["--sprite-attribs", style] for style in ("spritepad", "seuck", "blank")],
    ]:
        for to in ("spd5", "spd3", "spd1", "spd0", "spdx", "ctt9"):
            yield ["import", "--to", to, "-o", "out.spd", *args]
        yield ["import", "-o", "out.spd", *args]
        yield ["import", "-o", "out.bin", *args]


# A damaged file can make Nim set aside 770 MB, and several at once once filled the memory of
# the machine, so that the kernel stopped other programs. Both versions get no more than this.
MEMORY = 300 * 1024 * 1024
WORKERS = 4


def limited(memory):
    """The command that runs a program with at most `memory` bytes, or without a limit for 0.
    By the shell: a `preexec_fn` makes Python fork itself for every run, which is slow."""
    return ["/bin/sh", "-c", f'ulimit -v {memory // 1024}; exec "$0" "$@"'] if memory else []


def run(program, args, memory=MEMORY):
    """Runs in a folder of its own, and gives what was written there too."""
    with tempfile.TemporaryDirectory() as cwd:
        r = subprocess.run([*limited(memory), program, *args], capture_output=True, timeout=120, cwd=cwd)
        files = {p.name: p.read_bytes() for p in sorted(pathlib.Path(cwd).iterdir())}
    return r.returncode, r.stdout, r.stderr, files


# Nim counts the copies of chars made while reading, the port only the file's chars. The
# same mistake lets some numbers through in Nim, which then crashes.
CELL_ERROR = re.compile(rb"(a tile cell uses char \d+ but there are) \d+( at offset \d+)")


# What is wrong in broken JSON, XML or compressed data is said by each language's library.
LIBRARY_ERROR = re.compile(rb"(not a Spritemate project: |not a Petmate workspace: |not a Tiled map: |not valid JSON: |"
                           rb"not valid XML: |the PNG's image data: |bad base64: ).*")


ZLIB_ERROR = re.compile(rb"(the PNG's image data|layer [^:]*): (incorrect |invalid |unknown compression |the compressed data ends early|"
                        rb"there is data after the end|the data decompresses to more)")


STRICT_ERROR = re.compile(rb": (not a Tiled map: |not a Spritemate project: |not a Petmate workspace: )")


def xml_tree(data):
    """`data` as nested tuples when it is XML, without the order of attributes."""
    def tree(e):
        return e.tag, sorted(e.attrib.items()), (e.text or "").strip(), [tree(c) for c in e]
    if not data.startswith(b"<?xml"):
        return data
    try:
        return tree(ET.fromstring(data))
    except ET.ParseError:
        return data


def shown(message):
    """`message` with each stretch of bytes that isn't UTF-8 as one mark: Nim gives the bytes as they are."""
    return re.sub("\ufffd+", "\ufffd", message.decode(errors="replace"))


def accepted(args, nim, pst):
    """Why a difference is all right, or None."""
    if LIBRARY_ERROR.search(nim[2]) and nim[:2] == pst[:2] and nim[3] == pst[3] \
            and LIBRARY_ERROR.sub(rb"\1", nim[2]) == LIBRARY_ERROR.sub(rb"\1", pst[2]):
        return "a library's own words in a message"
    # Only for the copies made here: the files of the repository must give the same.
    if ZLIB_ERROR.search(pst[2]) and pst[0] == 1 and str(ROOT) not in args[-1] + args[-2]:
        return "zlib refuses damaged data that Nim reads on"
    if STRICT_ERROR.search(pst[2]) and pst[0] == 1 and str(ROOT) not in args[-1] + args[-2] and nim[0] < 3:
        return "the port's XML or JSON reader refuses damaged text"
    if b"not a Tiled map: unknown_xml_doc" in nim[2] and str(ROOT) not in args[-1] + args[-2]:
        return "Nim's XML reader refuses a damaged declaration"
    # `map:ground-lo` in asm and c: Nim looks for the layer `ground-lo`, the port writes both halves.
    if b"has no tile layer ground-lo" in nim[2] and "map:ground-lo" in args and pst[0] == 0:
        return "Nim can't write map:LAYER-lo as source"
    if nim[0] == pst[0] and nim[2] == pst[2] and xml_tree(nim[1]) == xml_tree(pst[1]) \
            and {n: xml_tree(d) for n, d in nim[3].items()} == {n: xml_tree(d) for n, d in pst[3].items()}:
        return "the same XML with its attributes in another order"
    if b"out of memory" in nim[2] and pst[0] == 1 and pst[2].startswith(b"batchpad: "):
        return "Nim ran out of memory, the port gave an error"
    if b"unhandled exception" in nim[2] and pst[0] == 1 and pst[2].startswith(b"batchpad: "):
        return "Nim crashed, the port gave an error"
    if nim[:2] == pst[:2] and nim[3] == pst[3] and shown(nim[2]) == shown(pst[2]):
        return "a name that isn't UTF-8, shown in a message"
    if CELL_ERROR.sub(rb"\1\2", nim[2]) == CELL_ERROR.sub(rb"\1\2", pst[2]) and nim[:2] == pst[:2]:
        return "Nim counted char copies in a message"
    return None


def digest(result, tmp):
    """A short digest of a run, without the folders that change from run to run."""
    h = hashlib.sha256()
    code, out, err, files = result
    for part in (str(code).encode(), out, err, *(x for k, v in files.items() for x in (k.encode(), v))):
        part = part.replace(str(tmp).encode(), b"$TMP").replace(str(ROOT).encode(), b"$ROOT")
        h.update(len(part).to_bytes(8, "little") + part)
    return h.hexdigest()[:12]


def check_recorded(o, todo, tmp):
    """Runs the port only, and compares with (or with --record, writes) the recorded digests."""
    path = pathlib.Path(o.expected)
    with concurrent.futures.ThreadPoolExecutor(WORKERS) as pool:
        digests = list(pool.map(lambda a: digest(run(o.pst, a, o.pst_memory * 2**20), tmp), todo))
    if o.record:
        text = f"mutations {o.mutations}\n" + "".join(d + "\n" for d in digests)
        path.write_bytes(gzip.compress(text.encode(), mtime=0))
        print(f"{len(todo)} runs recorded in {path}")
        return 0
    expected = gzip.decompress(path.read_bytes()).decode().split()[2:]
    if len(expected) != len(todo):
        print(f"{len(todo)} runs, but {len(expected)} recorded: the test files or the jobs changed, "
              "record again (--record) once the output is checked")
        return 1
    different = [i for i, (d, e) in enumerate(zip(digests, expected)) if d != e]
    for i in different[:15]:
        code, out, err, files = run(o.pst, todo[i], o.pst_memory * 2**20)
        sizes = ", ".join(f"{k} {len(v)}" for k, v in files.items())
        print(" ".join(todo[i]))
        print(f"  pst: exit {code}, {len(out)} bytes, files [{sizes}], {err.decode(errors='replace').strip()[:250]}")
    print(f"{len(todo)} runs, {len(different)} different from the recorded output")
    return 1 if different else 0


def changed(rnd, data, n, keep):
    """Copy `n` of `data` with bytes changed or cut off, after the first `keep`."""
    d = bytearray(data)
    if n % 4 == 0:
        return d[: rnd.randrange(keep, len(d))]
    for _ in range(rnd.randint(1, 3)):
        # the header decides the most, so half the changes go there
        end = min(len(d), 30) if rnd.random() < 0.5 else len(d)
        d[rnd.randrange(keep, end)] = rnd.choice([0, 1, 2, 3, 4, 8, 255, rnd.randrange(256)])
    return d


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--nim", default=str(ROOT / "bin/batchpad"))
    ap.add_argument("--pst", default=str(ROOT / "bin/batchpad-pst"))
    ap.add_argument("--only", default="", help="only command lines that hold this text")
    ap.add_argument("--mutations", type=int, default=12, help="changed copies per file")
    ap.add_argument("--pst-memory", type=int, default=MEMORY // 2**20,
                    help="MB the port may use, 0 for no limit (Wine, for a Windows build, needs more)")
    ap.add_argument("--expected", nargs="?", const=str(ROOT / "pasthon/tests/expected.txt.gz"),
                    help="compare the port with recorded digests instead of with Nim")
    ap.add_argument("--record", action="store_true", help="with --expected: record the port's output")
    ap.add_argument("files", nargs="*", type=pathlib.Path)
    o = ap.parse_args()
    # Each run starts in a folder of its own.
    o.nim, o.pst = (str(pathlib.Path(x).resolve()) if "/" in x else x for x in (o.nim, o.pst))
    if o.expected and not o.record:
        # as many changed copies as when the output was recorded
        o.mutations = int(gzip.decompress(pathlib.Path(o.expected).read_bytes()).split(maxsplit=2)[1])
    rnd = random.Random(1)
    with tempfile.TemporaryDirectory() as tmp:
        folder = pathlib.Path(tmp) / "generated"
        folder.mkdir()
        files = [f.resolve() for f in o.files]
        todo = []
        if not files:
            for pattern in ("ctm*/*.ctm", "spd*/*.spd", "spr/*.spr", "ctt*/*.ctt", "tmd/*.tmd", "spm/*.spm",
                            "petmate/*.petmate", "seuck/*.[ABP]*", "png/*.png", "bmp/*.bmp", "tiled/*.tmx", "tiled/*.json", "tiled/*/*.tm?",
                            "tiled/*/*/*.tm?", "tiled/*/*/*.json"):
                files += sorted((ROOT / "tests/files").glob(pattern))
            files += generated(rnd, folder)
            todo += import_jobs(rnd, folder)
            games = list(seuck_game(rnd, folder))
            files += games
            todo += inject_jobs(games)
        tiled = ROOT / "tests/files/tiled"
        shutil.copytree(tiled, pathlib.Path(tmp) / "tiled")
        for f in files:
            todo += jobs(f, True)
            for n in range(o.mutations):
                # A changed Tiled map stays next to the tilesets and templates it names.
                where = pathlib.Path(tmp) / f.parent.relative_to(tiled.parent) if tiled in f.parents else pathlib.Path(tmp)
                p = where / f"{f.parent.name}-{f.stem}-{n}{f.suffix}"
                p.write_bytes(changed(rnd, f.read_bytes(), n, 3))
                todo += jobs(p, False)
        todo = [a for a in todo if o.only in " ".join(a)]
        if o.expected:
            if o.only or o.files:
                sys.exit("--expected runs every file, without --only")
            sys.exit(check_recorded(o, todo, tmp))
        counts = collections.Counter()
        different = []
        with concurrent.futures.ThreadPoolExecutor(WORKERS) as pool:
            for args, nim, pst in pool.map(lambda a: (a, run(o.nim, a), run(o.pst, a, o.pst_memory * 2**20)), todo):
                counts[f"exit {nim[0]}"] += 1
                if nim != pst:
                    why = accepted(args, nim, pst)
                    if why:
                        counts[why] += 1
                    else:
                        different.append((args, nim, pst))
        shown = set()
        for args, nim, pst in different:
            # one example of each kind of difference
            kind = (args[0], nim[0], pst[0], re.sub(rb"\S*/\S*|\d+", b"", nim[2] + pst[2])[:120])
            if kind in shown or len(shown) >= 15:
                continue
            shown.add(kind)
            print(" ".join(args))
            for name, (code, out, err, files) in (("nim", nim), ("pst", pst)):
                sizes = ", ".join(f"{k} {len(v)}" for k, v in files.items())
                print(f"  {name}: exit {code}, {len(out)} bytes, files [{sizes}], "
                      f"{err.decode(errors='replace').strip()[:250]}")
        print(f"{len(todo)} runs ({', '.join(f'{k}: {v}' for k, v in sorted(counts.items()))}), "
              f"{len(different)} different")
        sys.exit(1 if different else 0)


if __name__ == "__main__":
    main()

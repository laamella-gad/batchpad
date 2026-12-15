#!/usr/bin/env python3
"""Assembles the Pasthon port's asm output for every test file with 64tass, ACME, ca65 and
KickAssembler, checks that they make the same bytes, and compiles its C output with oscar64.

    pasthon/tests/assemble.py [--pst BIN] [FILE ...]

Each tool is used when it is on the PATH (KickAssembler: when KICKASS_JAR names its jar and
java is on the PATH) and left out otherwise. A file batchpad refuses is listed, not counted
as a problem."""
import argparse, concurrent.futures, os, pathlib, shutil, subprocess, sys, tempfile

ROOT = pathlib.Path(__file__).resolve().parents[2]
LIMITED = ["/bin/sh", "-c", 'ulimit -v 1500000; exec "$0" "$@"']
PATTERNS = ("ctm*/*.ctm", "spd*/*.spd", "spr/*.spr", "ctt*/*.ctt", "tmd/*.tmd", "spm/*.spm",
            "petmate/*.petmate", "seuck/*.[ABP]*", "tiled/*.tmx", "tiled/*.json", "tiled/*/*.tm?",
            "tiled/*/*/*.tm?", "tiled/*/*/*.json")
VARIANTS = [[], ["--cells", "16", "--prefix", "lv_"], ["--cells", "word", "--event-labels", "alt"]]


def assemblers():
    """The dialects whose assembler is here: the main file and the command."""
    found = {}
    if shutil.which("64tass"):
        found["64tass"] = ("* = $1000\n.include \"x.s\"\n", ["64tass", "-q", "-b", "-o", "out.bin", "main.s"])
    if shutil.which("acme"):
        found["acme"] = ("* = $1000\n!source \"x.s\"\n", ["acme", "-f", "plain", "-o", "out.bin", "main.s"])
    if shutil.which("ca65") and shutil.which("ld65"):
        found["ca65"] = (".include \"x.s\"\n",
                         ["sh", "-c", "ca65 -o main.o main.s && ld65 -t none -o out.bin main.o"])
    jar = os.environ.get("KICKASS_JAR", "")
    if jar and shutil.which("java"):
        # The JVM doesn't start under the memory limit: it gets its own.
        found["kickass"] = ("* = $1000\n#import \"x.s\"\n",
                            ["java", "-Xmx256m", "-jar", jar, "main.s", "-binfile", "-o", "out.bin"])
    return found


def run(cmd, cwd):
    if cmd[0] != "java":
        cmd = LIMITED + cmd
    return subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, errors="replace", timeout=120)


def check(pst, tools, oscar, f, variant):
    """The problems with one file and one set of options, and batchpad's refusal, if any."""
    problems, refused = [], None
    with tempfile.TemporaryDirectory() as tmp:
        made = {}
        for d, (main, cmd) in tools.items():
            dd = pathlib.Path(tmp) / d
            dd.mkdir()
            r = run([pst, "asm", "--dialect", d, *variant, "-o", "x.s", str(f)], dd)
            if r.returncode != 0:
                refused = r.stderr.strip()
                continue
            (dd / "main.s").write_text(main)
            a = run(cmd, dd)
            if a.returncode != 0:
                problems.append(f"{d}: {(a.stdout + a.stderr).strip()[:600]}")
            else:
                made[d] = (dd / "out.bin").read_bytes()
        if len(set(made.values())) > 1:
            problems.append(f"different bytes: { {d: len(b) for d, b in made.items()} }")
        if oscar:
            cd = pathlib.Path(tmp) / "c"
            cd.mkdir()
            r = run([pst, "c", *variant, "-o", "level.c", "--header", "level.h", str(f)], cd)
            if r.returncode == 0:
                (cd / "main.c").write_text("#include \"level.h\"\nint main(void) { return 0; }\n")
                c = run([oscar, "main.c", "-o=out.prg"], cd)
                if c.returncode != 0:
                    problems.append(f"oscar64: {(c.stdout + c.stderr).strip()[:600]}")
            elif refused is None and tools:
                problems.append(f"c refused, asm not: {r.stderr.strip()}")
            elif refused is None:
                refused = r.stderr.strip()
    return problems, refused


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--pst", default=str(ROOT / "bin/batchpad-pst"))
    ap.add_argument("files", nargs="*", type=pathlib.Path)
    o = ap.parse_args()
    tools = assemblers()
    oscar = shutil.which("oscar64")
    print("using", ", ".join([*tools, *(["oscar64"] if oscar else [])]) or "nothing")
    if not tools and not oscar:
        return 0
    files = [f.resolve() for f in o.files] or [p for pat in PATTERNS for p in sorted((ROOT / "tests/files").glob(pat))]
    jobs = [(f, v) for f in files for v in VARIANTS]
    bad = refused = 0
    with concurrent.futures.ThreadPoolExecutor(4) as ex:
        for (f, v), (problems, why) in zip(jobs, ex.map(lambda j: check(o.pst, tools, oscar, *j), jobs)):
            name = " ".join([str(f.relative_to(ROOT)) if f.is_relative_to(ROOT) else str(f), *v])
            if why is not None:
                refused += 1
                print(f"refused {name}: {why}")
            for p in problems:
                bad += 1
                print(f"FAIL {name}: {p}")
    print(f"{len(jobs)} runs, {refused} refused by batchpad, {bad} problems")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())

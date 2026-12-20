"""geotiff2jpeg INPUT... -o OUTDIR [--kmz] [--scale 0.25] [--bands 4 3 2]

INPUT can be files or folders (all *.tif/*.tiff inside are converted).
"""
from __future__ import annotations

import argparse
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from .core import to_jpeg, to_kmz


def _collect(inputs):
    for p in map(Path, inputs):
        if p.is_dir():
            yield from sorted(q for q in p.rglob("*") if q.suffix.lower() in (".tif", ".tiff"))
        else:
            yield p


def _names(files):
    """One output name per file; files with the same name in different folders get the folder name in front."""
    used, names = set(), []
    stems = [f.stem.lower() for f in files]
    for f, stem in zip(files, stems):
        base = name = f.stem if stems.count(stem) == 1 else f"{f.resolve().parent.name}_{f.stem}"
        n = 2
        while name.lower() in used:
            name, n = f"{base}_{n}", n + 1
        used.add(name.lower())
        names.append(name)
    return names


def _one(args):
    path, name, outdir, a = args
    out = Path(outdir) / name
    done = []
    try:
        done.append(to_jpeg(path, out, a.bands, a.scale, a.quality, *a.stretch))
        if a.kmz:
            done.append(to_kmz(path, out, a.bands, a.kmz_size, *a.stretch))
    except Exception as exc:  # report it and go on with the next file
        return path, done, str(exc)
    return path, done, None


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("inputs", nargs="+")
    p.add_argument("-o", "--outdir", default="jpeg")
    p.add_argument("--bands", type=int, nargs="+", default=[1, 2, 3], help="1-based band order for R G B")
    p.add_argument("--scale", type=float, default=1.0, help="0.25 = quarter-size preview")
    p.add_argument("--quality", type=int, default=90)
    p.add_argument("--stretch", type=float, nargs=2, default=[2, 98], metavar=("LOW", "HIGH"))
    p.add_argument("--kmz", action="store_true", help="also write a Google Earth KMZ overlay")
    p.add_argument("--kmz-size", type=int, default=2048)
    p.add_argument("-j", "--jobs", type=int, default=1)
    a = p.parse_args(argv)
    Path(a.outdir).mkdir(parents=True, exist_ok=True)
    files = list(dict.fromkeys(_collect(a.inputs)))
    if not files:
        p.error("no GeoTIFF found")
    jobs = [(f, name, a.outdir, a) for f, name in zip(files, _names(files))]
    if a.jobs > 1:
        with ProcessPoolExecutor(a.jobs) as ex:
            results = list(ex.map(_one, jobs))
    else:
        results = [_one(j) for j in jobs]
    for src, outs, problem in results:
        if outs:
            print(src.name, "->", ", ".join(o.name for o in outs))
        if problem:
            print(f"[failed] {src}: {problem}", file=sys.stderr)
    return 1 if any(problem for *_, problem in results) else 0


if __name__ == "__main__":
    raise SystemExit(main())

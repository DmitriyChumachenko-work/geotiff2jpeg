"""geotiff2jpeg INPUT... -o OUTDIR [--kmz] [--scale 0.25] [--bands 4 3 2]

INPUT can be files or folders (all *.tif/*.tiff inside are converted).
"""
from __future__ import annotations

import argparse
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from .core import to_jpeg, to_kmz


def _collect(inputs):
    for p in map(Path, inputs):
        if p.is_dir():
            yield from sorted(q for q in p.rglob("*") if q.suffix.lower() in (".tif", ".tiff"))
        else:
            yield p


def _out_names(files) -> dict:
    """Output stem per input; same-named files from different folders get the folder added."""
    stems = {}
    for f in files:
        stems.setdefault(f.stem.lower(), []).append(f)
    names = {}
    for group in stems.values():
        for f in group:
            names[f] = f.stem if len(group) == 1 else f"{f.parent.name}_{f.stem}"
    if len(set(n.lower() for n in names.values())) < len(names):  # still clashing: number them
        names = {f: f"{n}_{i}" for i, (f, n) in enumerate(names.items(), 1)}
    return names


def _one(args):
    path, outdir, a, stem = args
    out = Path(outdir) / stem
    try:
        done = [to_jpeg(path, out, a.bands, a.scale, a.quality, *a.stretch)]
        if a.kmz:
            done.append(to_kmz(path, out, a.bands, a.kmz_size, *a.stretch))
    except Exception as e:  # one bad file should not stop a batch
        return path, e
    return path, done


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
    files = list(_collect(a.inputs))
    if not files:
        p.error("no GeoTIFF found")
    names = _out_names(files)
    jobs = [(f, a.outdir, a, names[f]) for f in files]
    if a.jobs > 1:
        with ProcessPoolExecutor(a.jobs) as ex:
            results = list(ex.map(_one, jobs))
    else:
        results = [_one(j) for j in jobs]
    failed = 0
    for src, outs in results:
        if isinstance(outs, Exception):
            failed += 1
            print(src.name, "-> ERROR:", outs)
        else:
            print(src.name, "->", ", ".join(o.name for o in outs))
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())

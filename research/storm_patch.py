"""Re-run only the storm attack scenario (M6-3) of stored grid results under the current C17 rule.

v0.9.6 changed only how safety folds are handled (intention to treat). Honest runs and every other attack scenario are
bit-for-bit the same (defaults reproduce them), so the stored raw chunks are kept and only attacks["storm"] is
recomputed with the same seeds and attack repetitions as run_grid.py. Files are split round-robin over shards; each
shard rewrites its files in results/raw and removes the others, so the uploaded artifacts add up to the full set.

Usage: python3 storm_patch.py SHARD NSHARDS
"""
import glob
import json
import os
import sys

import measure as m

RESULTS = os.environ.get("SAVESAIL_RESULTS", "results")


def seed_base(grid, ci):
    base = grid[1:] if grid in ("NA", "NB", "NC", "ND") else grid  # newbuild grids reuse the base grid's seeds
    return (ord(base[0]) - 64 + 10 * (len(base) - 1)) * 100_000_000 + ci * 100_000


def patch_line(d):
    a = d.get("attacks", {}).get("storm")
    if not a or not a["n"]:
        return d, 0
    c = dict(m.BASE, **{k: v for k, v in d["cfg"].items() if k != "method"})
    new = dict(n=0, det=0, se=0.0, se2=0.0, su=0.0)
    for j in range(d["rep0"], d["rep0"] + a["n"]):
        o = m.evaluate(m.prepare(c, seed_base(d["grid"], d["cond"]) + j), {"storm": True})
        e = (o["r"] - o["truth"]) * 100
        new["n"] += 1
        new["det"] += int(o["detected"])
        new["se"] += e
        new["se2"] += e * e
        new["su"] += 0.0 if o["detected"] else e
    d["attacks"]["storm"] = new
    return d, new["n"]


def main():
    shard, nshards = int(sys.argv[1]), int(sys.argv[2])
    files = sorted(glob.glob(os.path.join(RESULTS, "raw", "*.jsonl")))
    runs = 0
    for i, path in enumerate(files):
        if i % nshards != shard:
            os.remove(path)
            continue
        lines = [json.loads(x) for x in open(path)]
        out = []
        for d in lines:
            d, k = patch_line(d)
            runs += k
            out.append(json.dumps(d))
        open(path, "w").write("\n".join(out) + "\n")
    print(json.dumps(dict(shard=shard, files=sum(1 for i in range(len(files)) if i % nshards == shard), storm_runs=runs)))


if __name__ == "__main__":
    main()

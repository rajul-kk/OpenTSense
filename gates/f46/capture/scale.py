"""F46: G81b's scale-factor rule, LSF = max(1, round(1e6 / (stop - start))) from an LSF-1 dry log.

Refuses a program whose verify result is non-zero or that did not finish (done=1). Writes "bench lsf" lines.
Usage: scale.py <dry log> <out scale.txt>
"""
import re
import sys
from pathlib import Path

PROGRAMS = ("cubic", "minver", "nbody", "primecount", "st")
PAT = re.compile(r"(\S+) wall_s=\d+ RESULT result=(\S+) done=(\d) .*start=(-?\d+) stop=(-?\d+)")


def scale_factors(lines):
    out = {}
    for line in lines:
        m = PAT.match(line)
        if not m or m.group(1) == "idle":                    # idle has no loop markers (as windows.py)
            continue
        b, res, done, s, e = m.group(1), m.group(2), m.group(3), int(m.group(4)), int(m.group(5))
        if res != "00000000" or done != "1" or e <= s:
            raise ValueError(f"{b}: result={res} done={done} start={s} stop={e}")
        out[b] = max(1, round(1e6 / (e - s)))
    return out


def main(dry, out):
    lsf = scale_factors(Path(dry).read_text().splitlines())
    missing = sorted(set(PROGRAMS) - set(lsf))
    if missing:
        raise ValueError(f"no dry result (crashed or killed sim) for {missing} in {dry}")
    Path(out).write_text("".join(f"{b} {v}\n" for b, v in sorted(lsf.items())))
    print(lsf)


if __name__ == "__main__":
    main(*sys.argv[1:3])

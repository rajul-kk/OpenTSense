"""OpenROAD PDNSim output files. Format notes: docs/code/power.md."""


def voltages(path, worst):
    """{instance: its worst terminal voltage}: worst = min for a supply net (VDD), max for a ground net (VSS)."""
    v = {}
    with open(path) as fh:
        next(fh)
        for line in fh:
            if not line.strip():
                continue
            inst, _, _, _, _, volt = line.rstrip().rsplit(",", 5)   # from the right: an instance name may hold a comma
            x = float(volt)
            v[inst] = worst(v[inst], x) if inst in v else x
    return v

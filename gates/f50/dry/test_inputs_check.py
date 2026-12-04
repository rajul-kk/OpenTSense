"""F50 dry, A26: the gated run's test-program inputs load with the same code, without reading any value.

For each test program: its VCD headers (signal names only, no body) carry the clock, the sleep-gate net and every flop
output net that `gating.py` needs, and each window has its OpenSTA power file. Prints counts only, no program names.
Usage: python gates/f50/dry/test_inputs_check.py <out.json>
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import gating


def main(out):
    by = json.loads(gating.SPLIT.read_text(encoding="utf-8"))["programs_by_split"]
    clock = gating.Clock()
    need = {x[2] for x in clock.flops.values()} | {gating.CLOCK_ROOT, clock.gate_net}
    res = {"programs": 0, "windows": 0, "windows_missing_power": 0, "windows_missing_nets": 0}
    for p in by["test"]:
        res["programs"] += 1
        for v in sorted((gating.RUN / p).glob("w*.vcd")):
            res["windows"] += 1
            names = {s.name.removeprefix("tb.dut.") for s in gating.vcdtoggle.parse_vcd_header(v)}
            res["windows_missing_nets"] += bool(need - names)
            res["windows_missing_power"] += not (gating.RUN / p / "power" / f"{v.stem}.txt").exists()
    res["ok"] = res["windows"] > 0 and res["windows_missing_nets"] == 0 and res["windows_missing_power"] == 0
    Path(out).write_text(json.dumps(res, indent=1), encoding="utf-8")
    print(json.dumps(res))


if __name__ == "__main__":
    main(sys.argv[1])

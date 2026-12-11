import json
import os
import shutil
import subprocess
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEMO = os.path.join(ROOT, "docs", "stage_demo")
RUN = """
const fs = require("fs"), [src, pilot] = process.argv.slice(1);
eval(fs.readFileSync(src, "utf8").split("/* recovery-math */")[1].split("/* end recovery-math */")[0]);
const P = JSON.parse(fs.readFileSync(pilot, "utf8"));
const f = b => { const u = Buffer.from(b, "base64"); return new Float32Array(u.buffer, u.byteOffset, u.length / 4); };
const T = f(P.truth), est = posteriorMean(f(P.mu), f(P.Phi), f(P.lam), f(P.resid), P.rank, P.sensors, P.readings, P.noise_K);
const nc = P.shape[1] * P.shape[2], b = P.dies.indexOf("bot"); let pk = -Infinity, se = 0;
for (let c = b * nc; c < (b + 1) * nc; c++) { pk = Math.max(pk, est[c]); se += (est[c] - T[c]) ** 2; }
console.log(JSON.stringify({ peak: pk, rmse: Math.sqrt(se / nc) }));
"""


@pytest.mark.skipif(shutil.which("node") is None, reason="node not installed")
def test_page_math_reproduces_case_139():
    pilot = os.path.join(DEMO, "pilot.json")
    out = json.loads(subprocess.run(["node", "-e", RUN, os.path.join(DEMO, "page.src.html"), pilot],
                                    capture_output=True, text=True, check=True).stdout)
    with open(pilot, encoding="utf-8") as fh:
        ref = json.load(fh)["check"]
    assert abs(out["peak"] - ref["field_model_bot_peak_K"]) < 0.01
    assert abs(out["rmse"] - ref["field_model_bot_rmse_K"]) < 0.01


def test_built_records_match_gate_records(tmp_path):
    out = tmp_path / "page.html"
    subprocess.run([sys.executable, os.path.join(DEMO, "build.py"), os.path.join(DEMO, "pilot.json"), str(out)], check=True)
    page = out.read_text(encoding="utf-8")
    rec = json.loads(page.split('<script id="records" type="application/json">')[1].split("</script>")[0].replace("<\\/", "</"))
    with open(os.path.join(ROOT, "gates", "g73", "record", "result.json"), encoding="utf-8") as fh:
        g73 = json.load(fh)
    with open(os.path.join(ROOT, "gates", "f46", "record", "gated", "result.json"), encoding="utf-8") as fh:
        f46 = json.load(fh)
    assert rec["g73"]["spearman"] == g73["spearman_dfs_err"]
    assert rec["g73"]["rows"] == [{k: r[k] for k in ("bond", "K", "die", "dfs", "err", "dfs_equal_power")} for r in g73["rows"]]
    assert rec["f46"]["bar"] == f46["bar"]
    assert rec["f46"]["scores"] == {tag: {arm: {k: s["arms"][arm][k] for k in ("group_mean", "group_min", "half_width_K")}
                                          for arm in ("pooled", "dwr_pool", "dwr_gmax", "act_class", "ctrl_median")}
                                    for tag, s in f46["scores"].items()}
    if shutil.which("node"):
        js = page.split("/* records-math */")[1].split("/* end records-math */")[0]
        run = js + "console.log(JSON.stringify([fewerBuried(R, 'dfs'), fewerBuried(R, 'dfs_equal_power')]));"
        got = json.loads(subprocess.run(["node", "-e", "const R = JSON.parse(process.argv[1]);" + run, json.dumps(rec["g73"]["rows"])],
                                        capture_output=True, text=True, check=True).stdout)
        n = len(g73["rows"]) // 2
        assert got == [f"{g73['buried_fewer_dfs']} / {n}", f"{g73['equal_power_control_buried_fewer']} / {n}"]

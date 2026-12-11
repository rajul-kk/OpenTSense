import json
import os
import shutil
import subprocess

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

# F68 Kaggle kernel (CPU): copies the bundle into the working directory, runs run.py dry (must reproduce F46's
# s2_workload with every check holding), then the sealed gated run only if the dry run did.
import hashlib
import json
import os
import shutil
import subprocess
import sys

W = "/kaggle/working"
SRC = "/tmp/src"                    # outside the working dir, so the output stays small
inp = [os.path.join("/kaggle/input", d) for d in os.listdir("/kaggle/input")]
root = next(dp for d in inp for dp, dn, fn in os.walk(d) if "opentsense" in dn and "gates" in dn)
shutil.copytree(root, SRC, dirs_exist_ok=True)
os.chdir(SRC)
RUN_SHA = "5c1bfc8804fbc4f051bd692a38451f6d5c03b6442f41d84a9f3667b8df66422b"   # registered gates/f68/run.py
bundle = json.load(open("gates/f68/bundle.sha256.json"))
if bundle.get("gates/f68/run.py") != RUN_SHA:
    sys.exit("run.py is not the registered one")
for rel, h in bundle.items():
    if hashlib.sha256(open(rel, "rb").read()).hexdigest() != h:
        sys.exit(f"bundle file differs from its manifest: {rel}")
rc = subprocess.call([sys.executable, "gates/f68/run.py", "dry", f"{W}/dry"])
dry = json.load(open(f"{W}/dry/result.json"))
if rc or dry["reason"] is not None or dry["verdict"] == "INVALID":
    sys.exit(f"dry rehearsal failed on Kaggle: {dry['reason']}")
rc = subprocess.call([sys.executable, "gates/f68/run.py", "gated", f"{W}/gated"])
shutil.copytree(f"{SRC}/gates/f68/record", f"{W}/record", dirs_exist_ok=True)
sys.exit(rc)

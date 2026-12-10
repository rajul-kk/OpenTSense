"""End-to-end smoke test (about 1-2 min: one sparse factorisation of G71's operator). Run with OTS_SMOKE=1."""
import os

import pytest

from opentsense.bench import smoke

PINNED = {"case_sha256": "220f2ba0f3f8a40b97c535101628e639e31af2e230a96dab821b81a57ee179d6",
          "score_sha256": "5b0ef165905f1459bc95e09e1fd4929cb91321ad1839cb5041fcd7171a861151"}


@pytest.mark.skipif(not os.environ.get("OTS_SMOKE"), reason="set OTS_SMOKE=1 (slow)")
@pytest.mark.skipif(not os.path.exists(smoke.OPERATOR), reason="G71's captured operator not present (gates/*/runs is not committed)")
def test_smoke_matches_pins():
    r = smoke.run()
    assert {k: r[k] for k in PINNED} == PINNED
    assert r["peak_err_K"]["field_model"] < r["peak_err_K"]["average"]

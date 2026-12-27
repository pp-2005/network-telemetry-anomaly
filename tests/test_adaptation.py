import sys
import unittest
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from ntad.adaptation import AffineAlignment, QuantileAlignment


def _frame(values, device="dev"):
    return pd.DataFrame({"device": device, "f": np.asarray(values, dtype=float), "g": np.arange(len(values), dtype=float)})


class AdaptationTests(unittest.TestCase):
    def test_affine_preserves_target_robust_z_in_reference_scale(self):
        ref = _frame(np.linspace(0, 10, 101))
        target = _frame(np.linspace(0, 10, 101) * 2 + 100)
        mask = pd.Series(True, index=ref.index)
        aa = AffineAlignment(["f", "g"]).fit(ref, mask, target, mask)
        test = _frame([110, 124, 130])
        out = aa.transform(test)
        c_ref = aa.ref_centers_.loc["dev", "f"]
        s_ref = aa.ref_scales_.loc["dev", "f"]
        c_tgt = aa.target_centers_.loc["dev", "f"]
        s_tgt = aa.target_scales_.loc["dev", "f"]
        expected = c_ref + ((test["f"].to_numpy() - c_tgt) / s_tgt) * s_ref
        np.testing.assert_allclose(out["f"].to_numpy(), expected, rtol=1e-6)

    def test_quantile_alignment_maps_target_marginal_to_reference(self):
        ref = _frame(np.linspace(0, 100, 101), device="a")
        target_cal = _frame(np.linspace(1000, 1100, 101), device="a")
        mask = pd.Series(True, index=ref.index)
        qa = QuantileAlignment(["f"]).fit(ref, mask, target_cal, pd.Series(True, index=target_cal.index))
        out = qa.transform(_frame([1000, 1050, 1100, 1200], device="a"))
        vals = out["f"].to_numpy()
        self.assertTrue(np.all(np.diff(vals) >= -1e-9))
        self.assertGreaterEqual(vals.min(), 0.0)
        self.assertLessEqual(vals.max(), 100.0)
        self.assertLessEqual(vals[0], 2.0)
        self.assertAlmostEqual(vals[2], 100.0, places=6)
        self.assertLess(abs(vals[1] - 50.0), 3.0)


if __name__ == "__main__":
    unittest.main()

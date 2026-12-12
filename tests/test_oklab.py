"""Run outside Krita: python -m unittest discover -s tests"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "pykrita", "oklch_picker"))
import oklab  # noqa: E402


class OklabTest(unittest.TestCase):
    def test_white_black(self):
        L, C, _h = oklab.srgb_to_oklch(1, 1, 1)
        self.assertAlmostEqual(L, 1.0, places=3)
        self.assertLess(C, 1e-3)
        L, C, _h = oklab.srgb_to_oklch(0, 0, 0)
        self.assertAlmostEqual(L, 0.0, places=6)

    def test_red_reference(self):
        # Reference from Ottosson's post: sRGB red = OKLab (0.6280, 0.2249, 0.1258)
        L, C, h = oklab.srgb_to_oklch(1, 0, 0)
        self.assertAlmostEqual(L, 0.6280, places=3)
        self.assertAlmostEqual(C, 0.2577, places=3)
        self.assertAlmostEqual(h, 29.23, places=1)

    def test_round_trip(self):
        for rgb in [(0.2, 0.5, 0.8), (0.9, 0.1, 0.4), (0.5, 0.5, 0.5), (0.05, 0.9, 0.3)]:
            back = oklab.oklch_to_srgb(*oklab.srgb_to_oklch(*rgb))
            for a, b in zip(rgb, back):
                self.assertAlmostEqual(a, b, places=4)

    def test_max_chroma_is_gamut_edge(self):
        for L, h in [(0.5, 30), (0.7, 140), (0.45, 265), (0.9, 100)]:
            c = oklab.max_chroma(L, h)
            self.assertTrue(oklab.in_gamut(oklab.oklch_to_linear(L, c, h)))
            self.assertFalse(oklab.in_gamut(oklab.oklch_to_linear(L, c + 0.01, h)))

    def test_cusp(self):
        # sRGB red is the most chromatic color at its own hue
        L, C = oklab.cusp(29.2338)
        self.assertAlmostEqual(L, 0.628, places=2)
        self.assertAlmostEqual(C, 0.2577, places=2)
        # blue's cusp is dark, yellow's is light
        self.assertLess(oklab.cusp(264.05)[0], 0.5)
        self.assertGreater(oklab.cusp(109.77)[0], 0.9)

    def test_grey_keeps_hue(self):
        self.assertEqual(oklab.srgb_to_oklch(0.5, 0.5, 0.5, hue_if_grey=123.0)[2], 123.0)

    def test_parse(self):
        L, C, h = oklab.parse("oklch(62.8% 0.258 29.2)")
        self.assertAlmostEqual(L, 0.628)
        self.assertAlmostEqual(C, 0.258)
        self.assertAlmostEqual(h, 29.2)
        L, C, h = oklab.parse("#ff0000")
        self.assertAlmostEqual(h, 29.23, places=1)
        self.assertIsNone(oklab.parse("nonsense"))
        self.assertEqual(oklab.to_hex((1, 0, 0)), "#ff0000")


if __name__ == "__main__":
    unittest.main()

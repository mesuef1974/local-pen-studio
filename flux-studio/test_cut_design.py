"""Cut piece: one connected part, real millimetres, and requests refused before any rendering."""
import re
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

import cv2
import numpy as np

import cut_design


def word(upright=False):
    """A stand-in for rendered text: a bar with a loose dot and, optionally, a rising stroke."""
    ink = np.zeros((600, 900), np.uint8)
    cv2.rectangle(ink, (0, 360), (899, 460), 255, -1)
    cv2.circle(ink, (650, 560), 36, 255, -1)
    if not upright:
        cv2.line(ink, (200, 400), (450, 40), 255, 60)
    return ink


class ComposeTests(unittest.TestCase):
    def test_one_piece_at_the_requested_size(self):
        piece = cut_design.compose(word(), 150)
        self.assertEqual((piece['pieces'], max(piece['widthMm'], piece['heightMm'])), (1, 150.0))
        self.assertIn(f'width="{piece["widthMm"]:.1f}', piece['svg'])
        self.assertTrue(piece['preview'].startswith('data:image/png;base64,'))
        self.assertGreaterEqual(len(piece['grips']), 2)  # the name enters the ring on both sides
        self.assertGreaterEqual(piece['neckMm'], cut_design.NECK * 150 / 124 - 0.01)  # sized up with the piece
        first = [float(re.search(r'M([\d.]+),', piece[key]).group(1)) for key in ('svg', 'mirroredSvg')]
        self.assertAlmostEqual(sum(first), piece['widthMm'], delta=0.1)

    def test_the_name_alone_reaches_the_ring_on_both_sides(self):
        layer = cut_design.place_name(word())
        ys, xs = np.nonzero(layer > 127)
        away = (np.column_stack([xs, ys]) - cut_design.C) / cut_design.S
        radius = np.hypot(*away.T)
        self.assertGreater(radius.max(), cut_design.IN + 1)
        self.assertLess(radius.max(), cut_design.IN + 4)
        contact = away[radius > cut_design.IN + 1]
        self.assertTrue(contact[:, 0].min() < 0 < contact[:, 0].max())


    def test_a_name_too_long_for_the_frame_is_refused(self):
        # A long thin line of text shrinks until its strokes are finer than the neck the cut can hold.
        ink = np.zeros((40, 900), np.uint8)
        cv2.rectangle(ink, (0, 18), (899, 20), 255, -1)
        with self.assertRaisesRegex(ValueError, 'أطول من أن يتسع'):
            cut_design.compose(ink)


    def test_latin_letters_slide_along_their_line_and_arabic_ones_take_the_shortest_way(self):
        body = np.zeros((400, 900), np.uint8)
        cv2.rectangle(body, (0, 0), (99, 399), 255, -1)
        cv2.rectangle(body, (0, 340), (899, 399), 255, -1)  # the nearest way from the letter is straight down
        ink = body.copy()
        cv2.rectangle(ink, (600, 100), (699, 300), 255, -1)

        def rows(image):
            ys = np.nonzero((image > 0) & (body == 0))[0]
            return int(ys.min()), int(ys.max())
        self.assertEqual(rows(cut_design.gather(ink, -18, along=True)), (100, 300))
        self.assertNotEqual(rows(cut_design.gather(ink, -18)), (100, 300))
        self.assertEqual([cut_design.runs_along(t) for t in ('Ali', '٢٠٢٦', 'A&M', 'علي', 'Ali علي')],
                         [True, True, True, False, False])

    def test_stems_side_by_side_are_parted_by_a_slit_and_tied_below_it(self):
        mm = cut_design.S
        stems = np.zeros((60 * mm, 60 * mm), np.uint8)
        cv2.rectangle(stems, (10 * mm, 10 * mm), (19 * mm, 49 * mm), 255, -1)  # the body
        cv2.rectangle(stems, (35 * mm, 25 * mm), (44 * mm, 49 * mm), 255, -1)  # a shorter stem on the same line
        out = cut_design.gather(stems, -cut_design.TOUCH * mm, along=True, scale=1.0)

        def gap(row):
            """The empty columns between the two letters in this row; 0 where they are joined."""
            return int(np.diff(np.nonzero(out[row])[0]).max()) - 1
        need = (2 * cut_design.THICKEN + cut_design.SLIT) * mm  # from edge pixel to edge pixel, one more than the gap
        self.assertAlmostEqual(gap(30 * mm), need - 1, delta=1)
        joined = sum(gap(row) == 0 for row in range(25 * mm, 49 * mm + 1))
        self.assertAlmostEqual(joined, cut_design.FOOT * mm, delta=2)
        self.assertEqual(gap(49 * mm), 0)  # the foot is at the bottom of the slit
        ys = np.nonzero(out[:, 25 * mm:])[0]
        self.assertEqual((ys.min(), ys.max()), (25 * mm, 49 * mm))  # still on its line
        # Without the scale of the placed name the stems simply touch, as before.
        self.assertEqual(int(np.diff(np.nonzero(cut_design.gather(stems, -18, along=True)[30 * mm])[0]).max()) - 1, 18)

    def test_a_letter_that_meets_its_neighbour_at_a_point_is_not_parted(self):
        mm = cut_design.S
        ink = np.zeros((60 * mm, 60 * mm), np.uint8)
        cv2.rectangle(ink, (10 * mm, 10 * mm), (19 * mm, 49 * mm), 255, -1)
        cv2.fillPoly(ink, [np.array([(30, 37), (42, 25), (42, 49)]) * mm], 255)  # its point faces the body
        out = cut_design.gather(ink, -cut_design.TOUCH * mm, along=True, scale=1.0)
        self.assertEqual(int(np.diff(np.nonzero(out[37 * mm])[0]).max()) - 1, 18)


class ReinforceTests(unittest.TestCase):
    def test_a_part_held_by_a_thin_neck_is_widened_where_it_is(self):
        mm = cut_design.S
        solid = np.zeros((40 * mm, 60 * mm), np.uint8)
        cv2.rectangle(solid, (0, 0), (25 * mm, 40 * mm), 1, -1)
        cv2.circle(solid, (40 * mm, 20 * mm), 8 * mm, 1, -1)
        cv2.line(solid, (25 * mm, 20 * mm), (32 * mm, 20 * mm), 1, int(0.6 * mm))  # the neck
        cv2.line(solid, (25 * mm, 5 * mm), (31 * mm, 5 * mm), 1, int(0.5 * mm))  # a thin tip that holds nothing
        before = solid.copy()
        self.assertEqual(cut_design.reinforce(solid), 0)
        core = cut_design.shrunk(solid, cut_design.NECK)
        self.assertEqual(cv2.connectedComponents(core, connectivity=8)[0] - 1, 1)
        ys, xs = np.nonzero(solid > before)
        self.assertTrue((xs.min() >= 23 * mm) and (xs.max() <= 34 * mm), 'ink added away from the neck')
        self.assertTrue((ys.min() >= 17 * mm) and (ys.max() <= 23 * mm), 'ink added away from the neck')


    def test_the_frame_alone_holds_together(self):
        # Every part of the frame survives the neck test, so no leaf hangs by a point.
        solid, _, weak = cut_design.solidify(cut_design.floral_ring())
        self.assertEqual(weak, 0)
        core = cut_design.shrunk(solid, cut_design.NECK)
        count, _, stats, _ = cv2.connectedComponentsWithStats(core, 8)
        areas = sorted(stats[1:, cv2.CC_STAT_AREA], reverse=True)
        self.assertTrue(all(a <= cut_design.LOOSE * cut_design.S ** 2 for a in areas[1:]), areas[:4])
        # Widening the joints leaves no pocket too small to cut.
        contours, hierarchy = cv2.findContours(solid, cv2.RETR_CCOMP, cv2.CHAIN_APPROX_NONE)
        smallest = min(cv2.contourArea(c) for i, c in enumerate(contours) if hierarchy[0][i][3] >= 0)
        self.assertGreaterEqual(smallest, (1.6 * cut_design.S) ** 2)

    def test_the_neck_test_by_distance_matches_the_disc(self):
        shape = np.zeros((600, 600), np.uint8)
        cv2.circle(shape, (300, 300), 200, 1, -1)
        cv2.line(shape, (0, 300), (599, 120), 0, 40)
        cv2.line(shape, (40, 0), (520, 599), 1, 47)
        for mm in (cut_design.NECK, 2 * cut_design.GROW):
            for fast, slow in ((cut_design.shrunk, cv2.erode), (cut_design.grown, cv2.dilate)):
                differ = np.count_nonzero(fast(shape, mm) != slow(shape, cut_design.disc(mm)))
                self.assertLess(differ, 0.005 * shape.size, (mm, fast.__name__))


class RequestTests(unittest.TestCase):
    def test_bad_requests_are_refused_before_rendering(self):
        bad = [{}, {'name': ' '}, {'name': 'a' * 31}, {'name': 'a\x00'}, {'name': '.'}, {'name': '\u0640'},
               {'name': '\u2665 +'}, {'name': 'a\u2605'}, {'name': 'مسك', 'sizeMm': 20},
               {'name': 'مسك', 'sizeMm': True}, {'name': 'مسك', 'sizeMm': float('nan')}]
        with patch.object(cut_design, 'render_name') as render:
            for data in bad:
                with self.subTest(data=data), self.assertRaises(ValueError):
                    cut_design.design(data)
        render.assert_not_called()

    def test_gift_symbols_are_accepted_with_a_letter(self):
        names = ('S+M', ' سارة  \u2665 ', 'محـــمد')
        self.assertEqual([cut_design.clean_name(n) for n in names], ['S+M', 'سارة \u2665', 'محـــمد'])

    def test_the_page_offers_the_same_fonts_with_the_same_default(self):
        page = (Path(__file__).parent / 'cut.html').read_text(encoding='utf-8')
        offered = re.findall(r'<option[^>]*>([^<]+)</option>', re.search(r'<select name="font">(.*?)</select>', page).group(1))
        self.assertEqual(tuple(offered), cut_design.FONTS)
        self.assertEqual(cut_design.FONTS[0], 'Sakkal Majalla')

    def test_unknown_font_is_refused(self):
        with self.assertRaises(ValueError):
            cut_design.render_name('مسك', "x'; calc; '")

    @unittest.skipUnless(sys.platform == 'win32', 'name rendering uses Windows GDI+')
    def test_text_is_data_not_script(self):
        # Arial: CI's Windows Server image lacks the Arabic supplemental fonts.
        with patch.object(cut_design, 'FONTS', ('Arial',)):
            ink = cut_design.render_name("a'); throw 1 #", 'Arial')
        self.assertGreater(ink.shape[1], ink.shape[0])


if __name__ == '__main__':
    unittest.main()

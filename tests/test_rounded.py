"""用自制图验证圆角、贴边印刷、方角以及无证据时的保守处理。"""
from pathlib import Path
import contextlib
import io
import json
import sys
import tempfile
import unittest
import zlib

import cv2
import numpy as np
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from paperdock.scanner import enhance, geometry, rounded, scan


def make_card(radius=51, background=(22, 43, 82), w=1320, projected=False):
    h = 834
    card = np.full((h, w, 3), (232, 228, 224), np.uint8)
    if radius:
        card[:] = background
        for x in (radius, w - 1 - radius):
            for y in (radius, h - 1 - radius):
                cv2.circle(card, (x, y), radius, (232, 228, 224), -1, cv2.LINE_AA)
        card[radius:-radius] = (232, 228, 224)
        card[:, radius:-radius] = (232, 228, 224)
    else:
        # 单个深色角块不能作为擦除另三个方角的依据。
        cv2.fillConvexPoly(card, np.int32([[0, 0], [0, 30], [30, 0]]), (30, 20, 15))
    cv2.line(card, (72, 16), (255, 16), (10, 10, 10), 4)
    cv2.circle(card, (72, 83), 25, (25, 25, 200), 5)
    cv2.putText(card, 'SAMPLE CARD', (310, 400), cv2.FONT_HERSHEY_SIMPLEX, 2, (27, 23, 22), 4)
    quad = np.float32([[125, 140], [1450, 92], [1398, 922], [168, 961]])
    size = (1580, 1080)
    if projected:
        size = (1880, 1420)
        pts = np.c_[geometry.frame(w, h) - [(w-1)/2, (h-1)/2], np.zeros(4)]
        rotation = cv2.Rodrigues(np.deg2rad([12., -17., 5.]))[0]
        camera = (pts @ rotation.T) + [0, 0, 1600]
        quad = np.float32(camera[:, :2] * 1480 / camera[:, 2:] + np.array(size)/2)
    matrix = cv2.getPerspectiveTransform(geometry.frame(w, h), quad)
    photo = cv2.warpPerspective(card, matrix, size, borderValue=background)
    return cv2.GaussianBlur(photo, (5, 5), 1.1)


class CornerTest(unittest.TestCase):
    def test_color_and_bw_outputs(self):
        with tempfile.TemporaryDirectory() as folder:
            base = Path(folder) / 'input.png'
            for k, mode in enumerate(['color', 'bw', 'color', 'bw']):
                with self.subTest(mode=mode, rotation=k):
                    jpg, pdf, report = [base.with_name(f'scan-{k}.' + suffix) for suffix in ('jpg', 'pdf', 'json')]
                    image = np.rot90(make_card(), k)
                    Image.fromarray(image[:, :, ::-1]).save(base)
                    data = scan.scan_one(base, jpg, pdf, report, mode=mode)
                    self.assertEqual(data['geometry']['rounded_corners_cleaned'], 4)
                    self.assertTrue(data['checks']['transparent_corners'])
                    self.assertEqual(json.loads(report.read_bytes()), data)
                    with Image.open(data['png']) as png:
                        self.assertEqual(png.format, 'PNG')
                        self.assertEqual(png.mode, 'LA' if mode == 'bw' else 'RGBA')
                        alpha = np.asarray(png.getchannel('A'))
                        self.assertEqual(list(png.size), data['output_size'])
                        self.assertLess(abs(max(png.size) / min(png.size) / (1320/834) - 1), .015)
                        self.assertTrue(np.any((alpha > 0) & (alpha < 255)))
                        self.assertTrue(np.all(alpha[160:-160] == 255))
                        self.assertTrue(np.all(alpha[:, 160:-160] == 255))
                        for i in range(4):
                            self.assertEqual(np.rot90(alpha, i)[0,0], 0)
                        white = Image.new('RGB', png.size, 'white')
                        white.paste(png.convert('RGB'), mask=png.getchannel('A'))
                    contents = pdf.read_bytes()
                    self.assertIn(b'/SMask 6 0 R', contents)
                    stream = contents.split(b'6 0 obj\n')[-1].split(b'\nstream\n', 1)[1]
                    self.assertTrue(zlib.decompress(stream) == alpha.tobytes())
                    with Image.open(jpg) as f:
                        self.assertEqual(f.format, 'JPEG')
                        rgb = np.asarray(f.convert('RGB'))
                        self.assertLess(np.mean(abs(rgb.astype('int16')-np.asarray(white))), 2.)
                        out = np.rot90(rgb, data['orientation_deg'] // 90 - k)
                    for corner in range(4):
                        patch = np.rot90(out, corner)[:28, :28]
                        self.assertGreater(int(patch.min()), 210)
                    # 直边内侧的黑线与红圈仍应可见。
                    self.assertGreater(np.sum(out[:65, 120:440].max(2) < 60), 1000)
                    if mode == 'color':
                        red = out[70:225, 40:230].astype('int16')
                        self.assertGreater(np.sum(red[:, :, 0] - red[:, :, 2] > 90), 500)

    def test_asymmetric_alpha_follows_rotation(self):
        original = np.full((7, 11), 255, 'uint8')
        original[:2,:2] = [[0, 128], [64, 255]]
        masks = [((slice(0,2), slice(0,2)), np.float32([[1.,.5],[.75,0.]]))]
        for k in range(4):
            expected = np.rot90(original, -k)
            result = scan.card_alpha(expected.shape, k * 90, masks)
            np.testing.assert_array_equal(np.asarray(result), expected)

    def test_camera_projection_and_nonstandard_card(self):
        for width in (1320, 1427):
            image = make_card(w=width, projected=True)
            for k in (0, 1):
                pixels = np.ascontiguousarray(np.rot90(image, k))
                paper = geometry.document(pixels)
                self.assertEqual(len(paper.corners), 4)
                projection = geometry.proportions(paper.quad, pixels.shape[1], pixels.shape[0])
                self.assertLess(abs(max(projection, 1/projection) / (width/834) - 1), .01)
                self.assertEqual(paper.aspect_scale, 1.)

    def test_png_cli_and_name_collisions(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            src, dst = root/'in', root/'out'
            src.mkdir()
            dst.mkdir()
            photo = src/'copy.png'
            Image.fromarray(make_card(0)[:, :, ::-1]).save(photo)
            target = dst/'page.PNG'
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(scan.main([str(photo), '--out', str(target)]), 0)
            with Image.open(target) as image:
                self.assertEqual(image.mode, 'RGB')
            info = json.loads(target.with_suffix('.json').read_bytes())
            self.assertEqual(info['png'], str(target))
            self.assertFalse(info['checks']['transparent_corners'])
            self.assertTrue(target.with_suffix('.jpg').read_bytes() in target.with_suffix('.pdf').read_bytes())
            for output in (photo, photo.with_suffix('.jpg')):
                with self.assertRaises(ValueError):
                    scan.jobs([photo], output, None)
            (src/'sub').mkdir()
            (src/'sub/copy.png').write_bytes(photo.read_bytes())
            (dst/'copy-通用扫描.png').write_bytes(b'existing')
            jobs = scan.jobs([src], dst, None)
            self.assertEqual([job[1].stem for job in jobs], ['copy-通用扫描-2', 'copy-通用扫描-3'])

    def test_square_and_blank_are_retained(self):
        square = geometry.document(make_card(0))
        self.assertTrue(square.curves)
        self.assertFalse(square.corners)
        self.assertFalse(geometry.document(np.full((510, 800, 3), 220, 'uint8')).corners)

    def test_low_contrast_does_not_force_a_mask(self):
        self.assertFalse(geometry.document(make_card(background=(208, 211, 218))).corners)

    def test_fringe_does_not_erase_ink(self):
        band = np.full((16, 80, 3), 227, 'uint8')
        band[:3, :20] = (15, 15, 15)
        band[:5, 20:45] = (50, 60, 175)
        band[5:7, 45:60] = 32
        band[:7, 60:] = np.arange(123, 228, 15, dtype='uint8')[:, None, None]
        original = band.copy()
        rounded.soften_fringe(band)
        np.testing.assert_array_equal(band[:, :60], original[:, :60])
        self.assertGreater(int(band[0, -1, 0]), 200)

    def test_face_protection_does_not_create_luminance_mask_boundary(self):
        # 人像保护只能降低颜色增益，不能让椭圆区域改变纸面亮度。
        image = np.full((360, 520, 3), (225, 225, 225), dtype='uint8')
        with_face = enhance.enhance(image, [(190, 95, 140, 170)])
        without_face = enhance.enhance(image, [])
        np.testing.assert_array_equal(with_face, without_face)

    def test_enhancement_levels_only_change_pixels_after_geometry(self):
        image = make_card()
        disabled = enhance.enhance(image, [], level=0)
        np.testing.assert_array_equal(disabled, image)
        light = enhance.enhance(image, [], level=1)
        standard = enhance.enhance(image, [], level=2)
        strong = enhance.enhance(image, [], level=4)
        self.assertFalse(np.array_equal(light, image))
        self.assertFalse(np.array_equal(standard, image))
        self.assertFalse(np.array_equal(strong, image))
        self.assertLess(np.mean(np.abs(light.astype('int16') - image.astype('int16'))),
                        np.mean(np.abs(standard.astype('int16') - image.astype('int16'))))
        self.assertLess(np.mean(np.abs(standard.astype('int16') - image.astype('int16'))),
                        np.mean(np.abs(strong.astype('int16') - image.astype('int16'))))

    def test_scan_report_records_enhancement_level(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            source = root / 'input.jpg'
            Image.fromarray(make_card()[:, :, ::-1]).save(source)
            for level in (0, 2, 4):
                report = scan.scan_one(source, root/f'{level}.jpg', root/f'{level}.pdf',
                                       root/f'{level}.json', enhancement_level=level)
                self.assertEqual(report['enhancement_level'], level)
                self.assertEqual(report['enhancement_name'], enhance.ENHANCEMENT_NAMES[level])


if __name__ == '__main__':
    unittest.main()

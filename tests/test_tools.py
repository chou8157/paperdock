"""Public fixtures only. No browser, model downloads, or user data required."""
import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch
from zipfile import ZipFile

from PIL import Image
from pypdf import PdfReader, PdfWriter

from paperdock.__main__ import main
from paperdock.documents import extract, pack
from paperdock.images import compress, merge
from paperdock.server import process


def photo(fmt='JPEG', size=(300,190), color='blue'):
    buf = io.BytesIO()
    Image.new('RGBA' if fmt=='PNG' else 'RGB', size, color).save(buf, fmt)
    return buf.getvalue()


def archive(items):
    buf = io.BytesIO()
    with ZipFile(buf, 'w') as z:
        for name, data in items:
            z.writestr(name, data)
    return buf.getvalue()


class ToolTest(unittest.TestCase):
    def test_jpeg_exact_and_transparent_white(self):
        data = photo()
        self.assertEqual(compress(data)[1]['jpg'], data)
        transparent = photo('PNG', color=(240,0,90,0))
        info, files = compress(transparent)
        self.assertFalse(info['passthrough'])
        self.assertEqual(Image.open(io.BytesIO(files['jpg'])).getpixel((1,1)), (255,255,255))

    def test_limits(self):
        data = (Path(__file__).parents[1]/'paperdock/web/card.jpg').read_bytes()
        for limit in (1,150):
            info, files = compress(data, limit)
            self.assertLessEqual(len(files['jpg']),limit*1000)
            self.assertEqual(info['output_bytes'],len(files['jpg']))
        with self.assertRaises(ValueError):
            compress(data, 0)

    def test_merge_placement_and_order(self):
        info, files = merge(photo(color='red'), photo(), scan=False)
        self.assertFalse(info['scanned'])
        self.assertEqual(info['scans'], [])
        image = Image.open(io.BytesIO(files['jpg']))
        pdf = PdfReader(io.BytesIO(files['pdf']))
        self.assertEqual(len(pdf.pages),1)
        self.assertEqual(list(pdf.pages[0].mediabox),[0,0,595,842])
        self.assertIn(files['jpg'], files['pdf'])
        for key,top,channel in [('front_box',.254,0), ('back_box',.559,2)]:
            x,y,w,h = info[key]
            self.assertAlmostEqual((x+w/2)/image.width,.5,delta=.001)
            # Height binds first on a 300 × 190 card. Both bounds must be respected.
            expected = min(round(image.width*.434)/300, round(image.height*.187)/190)
            self.assertEqual((w,h),(round(300*expected),round(190*expected)))
            self.assertAlmostEqual(y/image.height,top,delta=.003)
            self.assertAlmostEqual(w/h,300/190,delta=.003)
            self.assertGreater(image.getpixel((x+w//2,y+h//2))[channel],245)

    def test_weak_edges_are_visible_in_merge_and_bundle(self):
        data = photo()
        fallback = dict(confidence=.18, warnings=['full frame'], checks={'safe_fallback':True})
        with patch('paperdock.images.scan_photo',return_value=(fallback,{'jpg':data})):
            info, _ = merge(data, data, dpi=96)
            self.assertEqual(info['full_frame_sides'], ['front', 'back'])
            with tempfile.TemporaryDirectory() as d, redirect_stdout(io.StringIO()) as stdout:
                src = Path(d)/'image.jpg'
                src.write_bytes(data)
                self.assertEqual(main(['bundle','--name','batch','--card',str(src),str(src),'-o',d]),0)
                self.assertEqual(json.loads(stdout.getvalue())['full_frame_count'], 2)

    def test_scan_failure_does_not_silently_use_original(self):
        with patch('paperdock.images.scan_photo',side_effect=ValueError('failed')):
            with self.assertRaisesRegex(ValueError,'failed'):
                merge(photo(),photo())

    def test_explicit_package_names_and_collisions(self):
        info, files = pack([('照片 2025-01-01.jpg',b'a'),('照片.JPG',b'b'),('微信图片_20260202102233.jpg',b'c')], '演示 ＋ 材料')
        self.assertTrue(info['structure_ok'])
        with ZipFile(io.BytesIO(files['zip'])) as z:
            self.assertEqual(z.namelist(),['演示+材料/照片.jpg','演示+材料/照片(2).jpg','演示+材料/未命名.jpg'])
            self.assertEqual([z.read(n) for n in z.namelist()],[b'a',b'b',b'c'])
        for name in ('..','../path','C:\\root','NUL'):
            with self.assertRaises(ValueError):
                pack([('valid.jpg',b'a')],name)

    def test_nested_docx_and_unsafe_zips(self):
        data = photo()
        doc = archive([('word/media/image1.jpeg',data),('docProps/thumbnail.jpg',b'not wanted')])
        nested = archive([('sub/cards.docx',doc),('a/x.jpg',b'one'),('b/x.jpg',b'two')])
        info, files = extract([('raw.zip',nested)])
        self.assertEqual(list(files.values()),[data,b'one',b'two'])
        self.assertEqual([i['name'] for i in info['files']],['cards-01.jpeg','x.jpg','x(2).jpg'])
        with self.assertRaises(ValueError):
            extract([('raw.zip',archive([('../out.jpg', data)]))])

    def test_pdf_images_and_preservation(self):
        data = io.BytesIO()
        writer = PdfWriter()
        writer.add_blank_page(width=300,height=400)
        writer.write(data)
        info, files = extract([('source.pdf', data.getvalue())])
        self.assertEqual(list(files.values()), [data.getvalue()])
        _, merged = merge(photo(),photo(),scan=False,dpi=96)
        info, files = extract([('card.pdf',merged['pdf'])])
        self.assertEqual(info['warnings'],[])
        self.assertEqual(list(files.values()), [merged['pdf'],merged['jpg']])

    def test_transport_matches_cli_and_validates_bounds(self):
        data = photo()
        meta = json.dumps({'files':[{'name':'abc.jpg','size':len(data)}],'limit':150}).encode()
        self.assertEqual(process('/compress',meta+data,len(meta)),compress(data))
        with self.assertRaises(ValueError):
            process('/compress',meta+data[:-1],len(meta))

    def test_batch_naming_and_no_overwrite(self):
        with tempfile.TemporaryDirectory() as d, redirect_stdout(io.StringIO()):
            root = Path(d)
            (root/'sub').mkdir()
            (root/'f.jpg').write_bytes(photo())
            (root/'sub'/'f.jpg').write_bytes(photo(color='red'))
            out = root/'result'
            self.assertEqual(main(['compress',d,'-o',str(out)]),0)
            self.assertEqual(len(list(out.iterdir())),2)
            self.assertEqual(main(['compress',str(root/'f.jpg'),'-o',str(root/'sub/f.jpg')]),1)
            self.assertEqual((root/'sub/f.jpg').read_bytes(),photo(color='red'))

    def test_bundle_only_contains_requested_files(self):
        with tempfile.TemporaryDirectory() as d, redirect_stdout(io.StringIO()):
            src = Path(d)/'a.jpg'
            src.write_bytes(photo())
            args = ['bundle','--name','test','--compress',str(src),'--include',str(src),'-o',d]
            self.assertEqual(main(args),0)
            with ZipFile(Path(d)/'test.zip') as z:
                self.assertEqual(z.namelist(),['test/a.jpg','test/a(2).jpg'])
                self.assertEqual(z.read('test/a.jpg'),src.read_bytes())
            self.assertEqual(main(args),1)
            self.assertEqual(main(['bundle','--name','error','--include',str(src),'--scan',d+'/missing.jpg','-o',d]),1)
            self.assertFalse((Path(d)/'error.zip').exists())

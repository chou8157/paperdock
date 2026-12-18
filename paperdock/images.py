"""Single-image operations shared by the CLI and the loopback application."""
import io
import tempfile
from pathlib import Path

from PIL import Image, ImageOps

IMAGES = {'.jpg', '.jpeg', '.png', '.webp', '.bmp'}


def open_image(data, *, scan=False):
    formats = ('JPEG', 'PNG') if scan else ('JPEG', 'PNG', 'WEBP', 'BMP')
    image = Image.open(io.BytesIO(data), formats=formats)
    w, h = image.size
    if (w * h > 52_000_000 or max(w, h) > 16_000 or getattr(image, "is_animated", False)
            or (scan and (min(w, h) < 8 or max(w, h) > min(w, h) * 12))):
        image.close()
        raise ValueError('图片尺寸、比例或帧数不支持。请提供静态图片，最大 5200 万像素、长边 16000 px。')
    return image


def rgb(image):
    image = ImageOps.exif_transpose(image)
    if 'A' in image.getbands() or 'transparency' in image.info:
        rgba = image.convert('RGBA')
        result = Image.new('RGB', image.size, 'white')
        result.paste(rgba, mask=rgba.getchannel('A'))
        return result
    return image.convert('RGB')


def jpeg(image, quality):
    output = io.BytesIO()
    image.save(output, 'JPEG', quality=quality, optimize=True)
    return output.getvalue()


def compress(data, max_kb=150):
    """Keep compliant JPEGs intact. Reduce dimensions only after testing quality 50."""
    if type(max_kb) is not int or not 1 <= max_kb <= 50000:
        raise ValueError('大小上限应为 1 到 50000 之间的整数 KB。')
    limit = max_kb * 1000
    with open_image(data) as source:
        source.load()
        keep = source.format == 'JPEG' and len(data) <= limit
        image = rgb(source)
    info = dict(input_bytes=len(data), input_kb=len(data)/1000, max_bytes=limit,
                source_size=image.size, passthrough=keep)
    output, quality = data, None
    current = image
    if not keep:
        while True:
            output = jpeg(current, 50)
            if len(output) <= limit:
                break
            if max(current.size) == 1:
                raise ValueError('无法在指定大小内编码有效 JPG。')
            factor = min(.92, (limit / len(output)) ** .5 * 1.08)
            current = image.resize(tuple(max(1, int(n * factor)) for n in current.size), Image.Resampling.LANCZOS)
        quality, high = 50, 95
        while quality < high:
            mid = (quality + high + 1) // 2
            attempt = jpeg(current, mid)
            if len(attempt) <= limit:
                quality, output = mid, attempt
            else:
                high = mid - 1
    info.update(output_size=current.size, quality=quality, output_bytes=len(output), output_kb=len(output)/1000)
    return info, {'jpg': output}


def scan_photo(data, enhancement_level=2):
    from .scanner.scan import scan_one
    with open_image(data, scan=True) as source:
        suffix = '.jpg' if source.format == 'JPEG' else '.png'
        source.verify()
    with tempfile.TemporaryDirectory(prefix='paperdock-') as directory:
        root = Path(directory)
        src = root / ('input' + suffix)
        src.write_bytes(data)
        info = scan_one(src, root/'scan.jpg', root/'scan.pdf', root/'scan.json', enhancement_level=enhancement_level)
        files = {'jpg': (root/'scan.jpg').read_bytes(), 'pdf': (root/'scan.pdf').read_bytes()}
        if info['png']:
            files['png'] = (root/'scan.png').read_bytes()
        for key in ('input', 'output', 'pdf', 'report', 'png'):
            if info[key]:
                info[key] = Path(info[key]).name
        return info, files


def merge(front, back, *, scan=True, dpi=300, enhancement_level=2):
    """Place each card inside a proportional bounding box, no cropping or stretching."""
    from .scanner.scan import pdf_bytes
    if type(dpi) is not int or not 72 <= dpi <= 600 or type(scan) is not bool:
        raise ValueError('请使用 72 至 600 DPI，并明确是否扫描。')
    width, height = round(210/25.4*dpi), round(297/25.4*dpi)
    page = Image.new('RGB', (width, height), 'white')
    info = dict(scanned=scan, page_px=page.size, dpi=dpi, scans=[], warnings=[])
    for side, label, data, pos in [('front', '正面', front, .254), ('back', '反面', back, .559)]:
        if scan:
            report, files = scan_photo(data, enhancement_level)
            info['scans'].append(report)
            info['warnings'].extend(f'{label}：{w}' for w in report['warnings'])
            data = files.get('png', files['jpg'])
        with open_image(data) as source:
            card = rgb(source)
        sw, sh = round(.434*width), round(.187*height)
        scale = min(sw/card.width, sh/card.height)
        w, h = max(1, round(card.width*scale)), max(1, round(card.height*scale))
        x, y = (width-w)//2, round(pos*height)+(sh-h)//2
        page.paste(card.resize((w, h), Image.Resampling.LANCZOS), (x, y))
        info[side+'_box'] = [x, y, w, h]
    preview = jpeg(page, 95)
    pdf = pdf_bytes(preview, width, height, 'a4', False, margin_mm=0)
    info['full_frame_sides'] = [side for side, report in zip(('front', 'back'), info['scans'])
                                if report['checks']['safe_fallback']]
    info.update(output_bytes=len(pdf), output_kb=len(pdf)/1000)
    return info, {'jpg': preview, 'pdf': pdf}

"""Lossless document intake and explicit, flat ZIP exports."""
from io import BytesIO
from pathlib import PurePosixPath
from zipfile import ZipFile, ZIP_DEFLATED

from .images import IMAGES
from .storage import clean_name, unique

MATERIALS = IMAGES | {'.pdf', '.docx', '.doc', '.txt', '.xlsx', '.xls', '.tif', '.tiff', '.gif'}
INPUTS = MATERIALS | {'.zip'}
MAX_TOTAL = 160 * 1024**2
MAX_COUNT = 300


def pack(files, name):
    name = clean_name(name, package=True)
    used, entries = set(), []
    output = BytesIO()
    with ZipFile(output, 'w', compression=ZIP_DEFLATED, compresslevel=3) as archive:
        for filename, data in files:
            if PurePosixPath(filename).suffix.lower() not in MATERIALS:
                raise ValueError('请选择图片、PDF 或办公文档。')
            target = unique(clean_name(filename), used)
            archive.writestr(name+'/'+target, data)
            entries.append(dict(name=target, bytes=len(data)))
    if not entries:
        raise ValueError('尚未添加要打包的文件。')
    with ZipFile(output) as check:
        if check.namelist() != [name+'/'+f['name'] for f in entries] or check.testzip():
            raise ValueError('压缩包校验失败。')
    data = output.getvalue()
    return dict(package=name, files=entries, output_bytes=len(data), structure_ok=True), {'zip': data}


def pdf_images(data):
    """Only expose image streams for simple, image-only pages. Always retain the PDF."""
    from pypdf import PdfReader
    reader = PdfReader(BytesIO(data))
    if reader.is_encrypted or len(reader.pages) > 100:
        return
    images = []
    for page in reader.pages:
        contents = page.get_contents()
        if contents is None or page.get('/Annots'):
            return
        ops = contents.operations
        if any(op not in (b'q', b'Q', b'cm', b'Do') for _, op in ops):
            return
        draws = [args[0] for args, op in ops if op == b'Do']
        if len(draws) != 1:
            return
        obj = page['/Resources']['/XObject'][draws[0]]
        if obj.get('/Subtype') != '/Image' or int(obj['/Width'])*int(obj['/Height']) > 52_000_000:
            return
        images.append((page, draws[0]))
    for page, key in images:
        image = page.images[key]
        yield PurePosixPath(image.name).suffix.lower(), image.data


def extract(files):
    entries, outputs, warnings, used = [], {}, [], set()
    expanded = produced = visited = 0

    def add(filename, data, kind):
        nonlocal produced
        produced += len(data)
        if produced > MAX_TOTAL or len(entries) >= MAX_COUNT:
            raise ValueError('提取结果过大，请拆分文件。')
        name = unique(clean_name(filename), used)
        key = 'file' + str(len(entries))
        entries.append(dict(name=name, key=key, kind=kind, bytes=len(data)))
        outputs[key] = data

    def visit(filename, data, level):
        nonlocal visited, expanded
        path = PurePosixPath(filename)
        ext, stem = path.suffix.lower(), path.stem
        if ext in ('.docx', '.zip'):
            if level > 3:
                raise ValueError('嵌套层数过多。')
            docx = ext == '.docx'
            count = 0
            with ZipFile(BytesIO(data)) as archive:
                for member in archive.infolist():
                    visited += 1
                    if visited > 2000:
                        raise ValueError('压缩包内文件数量超限。')
                    name = member.filename
                    if not member.flag_bits & 0x800:
                        try:
                            name = name.encode('cp437').decode('gbk')
                        except UnicodeError:
                            pass
                    part = PurePosixPath(name.replace('\\', '/'))
                    if part.is_absolute() or '..' in part.parts or ':' in str(part):
                        raise ValueError('压缩包内含非法路径。')
                    if member.is_dir() or any(s.startswith(('.', '~$')) or s == '__MACOSX' for s in part.parts):
                        continue
                    suffix = part.suffix.lower()
                    if docx and (part.parent != PurePosixPath('word/media') or suffix not in IMAGES | {'.gif', '.tif', '.tiff'}):
                        continue
                    if suffix not in INPUTS:
                        warnings.append(f'跳过不支持的文件：{part.name}')
                        continue
                    expanded += member.file_size
                    if expanded > MAX_TOTAL:
                        raise ValueError('解压后超过 160 MiB，请拆分材料。')
                    payload = archive.read(member)
                    count += 1
                    if docx:
                        add(f'{stem}-{count:02}{suffix}', payload, 'Word 内嵌图片')
                    else:
                        visit(part.name, payload, level+1)
            if not count:
                warnings.append(f'{filename} 未找到可提取的材料。')
        elif ext == '.pdf':
            add(filename, data, 'PDF 原件')
            try:
                for i, (suffix, payload) in enumerate(pdf_images(data), 1):
                    if suffix in MATERIALS:
                        add(f'{stem}-p{i}{suffix}', payload, 'PDF 内嵌图片')
            except Exception:
                warnings.append(f'{filename} 无法完整提取内嵌图片，已保留 PDF 原件。')
        elif ext in MATERIALS:
            add(filename, data, '原件')
        else:
            raise ValueError('不支持此文件格式。')

    for filename, data in files:
        visit(filename, data, 0)
    if not outputs:
        raise ValueError('未找到可提取的材料。')
    return dict(files=entries, warnings=warnings), outputs

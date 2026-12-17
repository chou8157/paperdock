"""Output safety and portable filenames."""
import os
import re
import unicodedata

TIMESTAMP = re.compile(r'\s*\d{4}[-_.年]\d{1,2}[-_.月]\d{1,2}日?(?:[ _-]?\d{1,2}[.：:]\d{2}(?:[.：:]\d{2})?)?(?:\(\d+\))?$')
WECHAT = re.compile(r'^微信图片[_-]\d{8,}[_\d-]*$')
FORBIDDEN = re.compile(r'[\\/:*?"<>|\x00-\x1f\x7f\u202a-\u202e\u2066-\u2069]')
DEVICE = re.compile(r'^(con|prn|aux|nul|com[1-9]|lpt[1-9])(?:\.|$)', re.I)


def write_new(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, 'xb', opener=lambda name, flags: os.open(name, flags, 0o600)) as stream:
        try:
            stream.write(data)
            stream.flush()
        except BaseException:
            stream.close()
            path.unlink(missing_ok=True)
            raise


def clean_name(value, *, package=False):
    value = unicodedata.normalize('NFC', value).replace('＋', '+')
    if package and FORBIDDEN.search(value):
        raise ValueError('压缩包名称不能包含路径或特殊字符。')
    value = re.sub(r'\s+', ' ', FORBIDDEN.sub('_', value)).strip(' .')
    if package:
        value = re.sub(r'\.zip$', '', value, flags=re.I).strip(' .')
        value = re.sub(r' *\+ *', '+', value)
        if not value or DEVICE.match(value) or len(value.encode()) > 200:
            raise ValueError('请填写有效的压缩包名称。')
        return value
    stem, ext = os.path.splitext(value)
    stem = TIMESTAMP.sub('', stem).strip(' ._')
    if not stem or WECHAT.fullmatch(stem):
        stem = '未命名'
    if DEVICE.match(stem):
        stem = '_' + stem
    return stem.encode()[:200].decode(errors='ignore') + ext.lower()[:12]


def unique(name, used):
    stem, ext = os.path.splitext(name)
    candidate, i = name, 1
    while candidate.casefold() in used:
        i += 1
        candidate = f'{stem}({i}){ext}'
    used.add(candidate.casefold())
    return candidate


def sources(paths, suffixes, exclude=None):
    for src in paths:
        if src.is_dir():
            if exclude and exclude.resolve() == src.resolve():
                raise ValueError('输出目录不能与输入目录相同。')
            for path in sorted(src.rglob('*')):
                if any(p.startswith(('.', '~$')) or p == '__MACOSX' for p in path.relative_to(src).parts):
                    continue
                if exclude and exclude.resolve().is_relative_to(src.resolve()) and path.resolve().is_relative_to(exclude.resolve()):
                    continue
                if path.is_file() and not path.is_symlink() and path.suffix.lower() in suffixes:
                    yield path
        elif src.is_file() and src.suffix.lower() in suffixes:
            yield src
        else:
            raise ValueError(f'文件不存在或格式不支持：{src.name}')

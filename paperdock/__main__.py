"""Run tools with python -m paperdock or the installed paperdock command."""
import argparse
import json
import sys
from pathlib import Path

from . import __version__
from .bundle import bundle
from .documents import INPUTS, MATERIALS, extract, pack
from .images import IMAGES, compress, merge
from .storage import clean_name, sources, unique, write_new


def parser():
    p = argparse.ArgumentParser(prog='paperdock', description='PaperDock · 离线文档工具')
    p.add_argument('--version', action='version', version=__version__)
    sub = p.add_subparsers(dest='tool', required=True)
    sub.add_parser('serve', help='打开本地工作台')
    sub.add_parser('scan', help='批量扫描，自动校正与增强')
    batch = sub.add_parser('bundle', help='组合扫描、压缩、拼版和原件，直接输出一个 ZIP')
    batch.add_argument('--name', required=True, help='压缩包及内部文件夹名')
    batch.add_argument('-o', '--out', required=True, type=Path, help='输出目录')
    batch.add_argument('--scan', action='append', default=[], type=Path, help='扫描为 PDF，可重复')
    batch.add_argument('--compress', action='append', default=[], type=Path, help='限额 JPG，可重复')
    batch.add_argument('--max-kb', type=int, default=150)
    batch.add_argument('--enhance', '--enhancement-level', dest='enhancement_level', type=int, choices=range(5), default=2,
                       help='扫描增强档位 0–4，默认 2')
    batch.add_argument('--card', action='append', nargs=2, metavar=('FRONT','BACK'), default=[], type=Path, help='正反面扫描拼版，可重复')
    batch.add_argument('--include', action='append', default=[], type=Path, help='原样加入文件，可重复')
    for key, help_text in [('compress','批量压缩为限额 JPG'), ('merge','正反面拼成 A4 PDF'),
                           ('pack','按清单或目录打包 ZIP'), ('extract','从 ZIP、DOCX、PDF 提取材料')]:
        cmd = sub.add_parser(key, help=help_text, description=help_text)
        if key == 'merge':
            cmd.add_argument('front', type=Path)
            cmd.add_argument('back', type=Path)
            cmd.add_argument('--scan', action=argparse.BooleanOptionalAction, default=True, help='默认先扫描，成品图使用 --no-scan')
            cmd.add_argument('--dpi', type=int, default=300)
            cmd.add_argument('--out-jpg', type=Path)
            cmd.add_argument('--enhance', '--enhancement-level', dest='enhancement_level', type=int, choices=range(5), default=2,
                             help='扫描增强档位 0–4，默认 2')
        else:
            cmd.add_argument('inputs', nargs='+', type=Path, help='文件或目录')
        if key == 'compress':
            cmd.add_argument('--max-kb', type=int, default=150)
        if key == 'pack':
            cmd.add_argument('--name', required=True, help='压缩包及内部文件夹名')
        cmd.add_argument('-o', '--out', type=Path, required=True, help='输出 PDF' if key=='merge' else '输出目录' + ('或单张 .jpg' if key=='compress' else ''))
    return p


def execute(args):
    out = args.out
    if args.tool == 'bundle':
        name = clean_name(args.name, package=True)
        target = out / (name+'.zip')
        if target.exists():
            raise FileExistsError('同名压缩包已存在，请更换名称或输出目录。')
        info, files = bundle(name, scans=args.scan, photos=args.compress, cards=args.card,
                             originals=args.include, max_kb=args.max_kb, enhancement_level=args.enhancement_level)
        write_new(target, files['zip'])
        return dict(info, output=str(target))
    if args.tool == 'merge':
        if out.suffix.lower() != '.pdf' or (args.out_jpg and args.out_jpg.suffix.lower() not in ('.jpg','.jpeg')):
            raise ValueError('请指定 .pdf 和可选的 .jpg 输出路径。')
        if args.out_jpg and args.out_jpg.exists():
            raise FileExistsError('页面图文件已存在。')
        info, files = merge(args.front.read_bytes(), args.back.read_bytes(), scan=args.scan, dpi=args.dpi,
                            enhancement_level=args.enhancement_level)
        write_new(out, files['pdf'])
        if args.out_jpg:
            write_new(args.out_jpg, files['jpg'])
        return dict(info, output=str(out))
    extensions = {'compress': IMAGES, 'pack': MATERIALS, 'extract': INPUTS}[args.tool]
    paths = list(sources(args.inputs, extensions, out))
    if not paths:
        raise ValueError('没有可处理的文件。')
    files = ((p.name, p.read_bytes()) for p in paths)
    if args.tool == 'pack':
        info, results = pack(files, args.name)
        target = out / (info['package']+'.zip')
        write_new(target, results['zip'])
        return dict(info, output=str(target))
    if args.tool == 'extract':
        info, results = extract(files)
        used = {p.name.casefold() for p in out.iterdir()} if out.is_dir() else set()
        for item in info['files']:
            item['name'] = unique(item['name'], used)
            write_new(out/item['name'], results[item['key']])
        return dict(info, output=str(out))
    single = out.suffix.lower() in ('.jpg','.jpeg') and not out.is_dir()
    if single and (len(paths) > 1 or args.inputs[0].is_dir()):
        raise ValueError('批量压缩请指定输出目录。')
    used = {p.name.casefold() for p in out.iterdir()} if out.is_dir() else set()
    results, failures = [], 0
    for path in paths:
        target = out if single else out/unique(clean_name(path.stem+'.jpg'), used)
        try:
            info, images = compress(path.read_bytes(), args.max_kb)
            write_new(target, images['jpg'])
            results.append(dict(info, input=str(path), output=str(target)))
        except Exception as exc:
            results.append(dict(input=str(path), error=str(exc)))
            failures += 1
    return dict(results=results, failures=failures)


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if argv[:1] == ['scan']:
        from .scanner.scan import main as scan
        return scan(argv[1:])
    if argv[:1] == ['serve']:
        from .server import main as serve
        return serve(argv[1:])
    args = parser().parse_args(argv)
    try:
        info = execute(args)
    except Exception as exc:
        info = dict(error=str(exc), failures=1)
    print(json.dumps(dict(tool=args.tool, **info), ensure_ascii=False))
    return 1 if info.get('failures') else 0


if __name__ == '__main__':
    raise SystemExit(main())

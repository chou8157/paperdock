"""One command for a mixed batch. Only explicitly chosen deliverables enter the ZIP."""
from .documents import pack
from .images import compress, merge, scan_photo


def bundle(name, *, scans=(), photos=(), cards=(), originals=(), max_kb=150, enhancement_level=2):
    entries, checks, warnings = [], [], []

    def record(label, data, operation, reports=()):
        entries.append((label, data))
        issues = [msg for report in reports for msg in report['warnings']]
        checks.append(dict(operation=operation, warnings=issues,
                           full_frame=[r['checks']['safe_fallback'] for r in reports],
                           confidence=[r['confidence'] for r in reports]))
        warnings.extend(f'{label} · {msg}' for msg in issues)

    for path in scans:
        info, files = scan_photo(path.read_bytes(), enhancement_level)
        record(path.stem+'.pdf', files['pdf'], 'scan', [info])
    for path in photos:
        info, files = compress(path.read_bytes(), max_kb)
        record(path.stem+'.jpg', files['jpg'], 'compress')
        checks[-1].update(input_bytes=info['input_bytes'], passthrough=info['passthrough'])
    for front, back in cards:
        info, files = merge(front.read_bytes(), back.read_bytes(), enhancement_level=enhancement_level)
        record('身份证.pdf', files['pdf'], 'merge', info['scans'])
    for path in originals:
        record(path.name, path.read_bytes(), 'include')
    result, files = pack(entries, name)
    for entry, check in zip(result['files'], checks):
        entry.update(check)
    result.update(warnings=warnings, full_frame_count=sum(sum(check['full_frame']) for check in checks))
    return result, files

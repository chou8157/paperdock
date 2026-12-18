#!/usr/bin/env python3
"""通用离线扫描。纸面分割、校正、增强及 PDF 导出。"""

from __future__ import annotations

import argparse
import io
import json
from pathlib import Path
import sys
import unicodedata
import zlib

import cv2
import numpy as np
from PIL import Image, ImageOps

from ..storage import write_new
from .geometry import document, rectify, skew, straightening
from .enhance import enhance, enhancement_name, enhancement_strength
from .classifier import classify, face_regions

TYPES = {".jpg", ".jpeg", ".png"}
VERSION = "portable-1.2"


def read_image(path):
    with Image.open(path, formats=('JPEG','PNG')) as im:
        if (im.width * im.height > 52_000_000 or max(im.size) > 16_000
                or max(im.size) > min(im.size) * 12 or getattr(im, 'is_animated', False)):
            raise ValueError('图像尺寸、比例或帧数不支持。')
        im = ImageOps.exif_transpose(im)
        if "A" in im.getbands() or "transparency" in im.info:
            rgba = im.convert("RGBA")
            im = Image.new("RGB", im.size, "white")
            im.paste(rgba, mask=rgba.getchannel("A"))
        return cv2.cvtColor(np.asarray(im.convert("RGB")), cv2.COLOR_RGB2BGR)


def pdf_bytes(jpg, w, h, paper, bw, alpha=None, *, margin_mm=10):
    """嵌入原分辨率的 JPEG。只有确认圆角时才附加逐像素透明度。"""
    if paper == "raw":
        pw, ph = w * 72 / 300, h * 72 / 300
        margin = 0
    else:
        pw, ph = (842, 595) if w > h else (595, 842)
        margin = margin_mm * 72 / 25.4
    s = min((pw - 2 * margin) / w, (ph - 2 * margin) / h)
    dw, dh = w * s, h * s
    matrix = f"q {dw:.5f} 0 0 {dh:.5f} {(pw-dw)/2:.5f} {(ph-dh)/2:.5f} cm /Scan Do Q".encode()
    space = "DeviceGray" if bw else "DeviceRGB"
    mask = " /SMask 6 0 R" if alpha is not None else ""
    objs = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 {pw:.5f} {ph:.5f}] /Resources << /XObject << /Scan 4 0 R >> >> /Contents 5 0 R >>".encode(),
        f"<< /Type /XObject /Subtype /Image /Width {w} /Height {h} /ColorSpace /{space}{mask} /BitsPerComponent 8 /Filter /DCTDecode /Length {len(jpg)} >>\nstream\n".encode()
        + jpg
        + b"\nendstream",
        f"<< /Length {len(matrix)} >>\nstream\n".encode() + matrix + b"\nendstream",
    ]
    if alpha is not None:
        compressed = zlib.compress(alpha.tobytes())
        objs.append(f"<< /Type /XObject /Subtype /Image /Width {w} /Height {h} /ColorSpace /DeviceGray /BitsPerComponent 8 /Filter /FlateDecode /Length {len(compressed)} >>\nstream\n".encode()
                    + compressed + b"\nendstream")
    buf = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
    offsets = []
    for i, obj in enumerate(objs, 1):
        offsets.append(len(buf))
        buf.extend(f"{i} 0 obj\n".encode() + obj + b"\nendobj\n")
    start = len(buf)
    count = len(objs) + 1
    buf.extend(f"xref\n0 {count}\n0000000000 65535 f \n".encode())
    for n in offsets:
        buf.extend(f"{n:010d} 00000 n \n".encode())
    buf.extend(f"trailer\n<< /Size {count} /Root 1 0 R >>\nstartxref\n{start}\n%%EOF\n".encode())
    return buf


def card_alpha(shape, turn, masks):
    """掩膜是转正前的背景覆盖率。反向旋转视图写入，避免再次插值。"""
    if not masks:
        return None
    opacity = np.full(shape, 255, np.uint8)
    view = np.rot90(opacity, turn // 90)
    for key, exterior in masks:
        view[key] = np.rint(255 * (1 - exterior))
    return Image.fromarray(opacity) if opacity.min() == 0 else None


def encode_jpeg(image):
    jpeg = io.BytesIO()
    image.save(jpeg, "JPEG", quality=96, optimize=True, subsampling=0, dpi=(300, 300))
    return jpeg.getvalue()


def scan_one(path, jpg, pdf, report, mode="color", paper="a4", *, png=None, enhancement_level=2):
    enhancement_strength(enhancement_level)
    img = read_image(path)
    h, w = img.shape[:2]
    if min(h, w) < 8:
        raise ValueError("图像尺寸太小。")
    region = document(img)
    preview = rectify(img, region, 0, preview=True)
    turn, orient_score, orient_method = classify(preview)
    angle = 0.0
    field = None
    if region.curves:
        preview = np.ascontiguousarray(np.rot90(preview, -turn // 90))
        gray_preview = cv2.cvtColor(preview, cv2.COLOR_BGR2GRAY)
        estimate, signal = skew(gray_preview)
        if estimate is not None and signal > 0.045 and 0.08 < abs(estimate) < 1.98:
            angle = estimate
        field = straightening(gray_preview, turn, angle)
    masks = []
    upright = rectify(img, region, turn, field, masks=masks)
    faces = face_regions(upright)
    bw = mode == "bw"
    result = enhance(upright, faces or [], bw, enhancement_level)
    H, W = result.shape[:2]
    alpha = card_alpha((H, W), turn, masks)
    if alpha is not None and png is None:
        png = jpg.with_suffix('.png')
    if png is not None and (key(png) in {key(p) for p in (path, jpg, pdf, report)} or png.is_dir()):
        raise ValueError('PNG 路径与原图、其他输出或目录冲突。')
    gray = result if bw else cv2.cvtColor(result, cv2.COLOR_BGR2GRAY)
    residual, signal = skew(gray)
    if signal < 0.04:
        residual = None
    image = Image.fromarray(result if bw else cv2.cvtColor(result, cv2.COLOR_BGR2RGB))
    # PDF 的颜色层和透明度分别编码。仅兼容 JPG 需要提前合成白纸。
    pdf_image = encode_jpeg(image)
    data = pdf_image
    if alpha is not None:
        white = Image.new(image.mode, image.size, 'white')
        white.paste(image, mask=alpha)
        data = encode_jpeg(white)
        image.putalpha(alpha)
        del white
    warnings = []
    # 边上仍有连续暗像素可能是纸角，也可能是贴边印刷。只做标记，不擦除。
    edge_dark = bool(region.curves) and any(
        np.sum(np.rot90(gray, k)[:4] < 95) >= 25 for k in range(4)
    )
    if edge_dark:
        warnings.append("边缘仍有暗像素，可能有翘角、阴影或贴边印刷。")
    if max(w, h) < 1200:
        warnings.append("输入分辨率偏低，放大无法恢复缺失的笔画。")
    if orient_method == 'model_unavailable':
        warnings.append('方向模型缺失、损坏或加载失败，已保留原方向。')
    if faces is None and not bw:
        warnings.append("人像定位模型不可用，仅使用通用色彩保护。")
    if not region.curves:
        warnings.append("没有足够的纸外缘证据，保留整幅照片。")
    if region.clipped:
        warnings.append("推测纸角超出拍摄范围，画外区域留白，未补画原件。")
    if len(region.corners) == 3:
        warnings.append("仅确认三个圆角，另一个角保留原样。")
    if orient_method == "uncertain":
        warnings.append("方向证据不足，已保留原方向。")
    if residual is None or abs(residual) >= 0.5:
        warnings.append("未能确认文字行倾角小于 0.5°。")
    if min(region.support, default=1) < 0.72:
        warnings.append("部分边缘较弱，可能有折角或阴影残留。")
    if bw:
        warnings.append("黑白模式不保留原图颜色。")
    score = min(0.97, region.quality, orient_score if orient_score else 0.22)
    if region.clipped or edge_dark or len(region.corners) == 3 or min(region.support, default=1) < 0.72:
        score = min(score, 0.45)
    if max(w, h) < 1200:
        score = min(score, 0.48)
    if residual is None or abs(residual) >= 0.5:
        score = min(score, 0.54)
    doc = {
        "version": VERSION,
        "engine": "portable",
        "orientation_model": "PP-LCNet_x1_0_doc_ori",
        "face_regions": None if faces is None else len(faces),
        "input": str(path),
        "output": str(jpg),
        "png": str(png) if png is not None else None,
        "pdf": str(pdf),
        "report": str(report),
        "mode": mode,
        "paper": paper,
        "enhancement_level": enhancement_level,
        "enhancement_name": enhancement_name(enhancement_level),
        "source_size": [w, h],
        "output_size": [W, H],
        "quad": region.quad.astype(float).round(2).tolist(),
        "confidence": round(float(score), 3),
        "orientation_deg": turn,
        "orientation_method": orient_method,
        "orientation_confidence": round(orient_score, 3),
        "detection_method": region.method,
        "geometry": {
            "side_support": region.support,
            "source_clipped": region.clipped,
            "rounded_corners_cleaned": len(region.corners),
            "aspect_method": ("arc_consensus" if region.aspect_scale != 1 else
                              "perspective" if region.curves else "original"),
            "source_axis_scale": round(region.aspect_scale, 5),
            "deskew_deg": angle,
            "residual_deg": residual,
        },
        "checks": {
            "safe_fallback": not region.curves,
            "transparent_corners": alpha is not None,
            "rectified": bool(region.curves),
            "long_edge_ge_2200": max(W, H) >= 2200,
            "skew_lt_0_5": None if residual is None else abs(residual) < 0.5,
            "orientation_supported": orient_score >= 0.5,
            "median_rgb": (
                np.median(result[::4, ::4, ::-1].reshape(-1, 3), axis=0).round(1).tolist()
                if not bw
                else None
            ),
            "dark_edge_detected": edge_dark,
            "content_preserved": None,
            "edge_error_le_2px": None,
            "background_removed": None,
        },
        "warnings": warnings,
    }
    if png is not None:
        buffer = io.BytesIO()
        image.save(buffer, 'PNG', compress_level=2, dpi=(300, 300))
        write_new(png, buffer.getvalue())
    write_new(jpg, data)
    write_new(pdf, pdf_bytes(pdf_image, W, H, paper, bw, alpha))
    write_new(report, json.dumps(doc, ensure_ascii=False, indent=2).encode())
    return doc


def key(path):
    return unicodedata.normalize("NFC", str(path.resolve())).casefold()


def jobs(inputs, out, report):
    many = len(inputs) > 1 or inputs[0].is_dir()
    file_out = out.suffix.lower() in TYPES | {'.pdf'} and not out.is_dir()
    if many and file_out:
        raise ValueError("批量输出请指定目录。")
    if not many and report and report.is_dir():
        raise ValueError("单文件报告需要 .json 文件名。")
    if many and report and report.suffix.lower() == ".json":
        raise ValueError("批量报告请指定目录。")
    sources = {}
    for src in inputs:
        if src.is_dir():
            if src.resolve() == out.resolve():
                raise ValueError("输出目录不能与输入目录相同。")
            for path in sorted(src.rglob("*")):
                if (
                    path.is_file() and not path.is_symlink()
                    and not any(p.startswith((".", "~$")) for p in path.relative_to(src).parts)
                    and path.suffix.lower() in TYPES
                    and not (
                        out.resolve().is_relative_to(src.resolve())
                        and path.resolve().is_relative_to(out.resolve())
                    )
                ):
                    sources[key(path)] = path
        elif src.is_file() and src.suffix.lower() in TYPES:
            sources[key(src)] = src
        else:
            raise ValueError(f"文件不存在或格式不支持，{src}")
    if not sources:
        raise ValueError("没有找到 JPG 或 PNG 图片。")
    used = set(sources)
    result = []
    for src in sources.values():
        if file_out:
            jpg = out if out.suffix.lower() in ('.jpg', '.jpeg') else out.with_suffix(".jpg")
            pdf = out if out.suffix.lower() == ".pdf" else out.with_suffix(".pdf")
        else:
            name = src.stem + "-通用扫描"
            jpg = out / (name + ".jpg")
            i = 1
            while (
                key(jpg) in used
                or jpg.exists()
                or jpg.with_suffix(".png").exists()
                or jpg.with_suffix(".pdf").exists()
                or jpg.with_suffix(".json").exists()
                or (many and report and (report / jpg.with_suffix(".json").name).exists())
            ):
                i += 1
                jpg = out / (name + f"-{i}.jpg")
            pdf = jpg.with_suffix(".pdf")
        js = (
            jpg.with_suffix(".json")
            if not report
            else (report / jpg.with_suffix(".json").name if many else report)
        )
        if js.suffix.lower() != ".json":
            raise ValueError("报告文件请使用 .json 扩展名。")
        png = out if file_out and out.suffix.lower() == '.png' else jpg.with_suffix('.png')
        for dst in (jpg, pdf, js, png):
            if key(dst) in used or dst.exists() or dst.is_symlink():
                raise ValueError(f"路径冲突，拒绝覆盖已有文件或目录 {dst}")
            used.add(key(dst))
        result.append((src, jpg, pdf, js))
    return result


def main(argv=None):
    p = argparse.ArgumentParser(prog="paperdock scan", description="全自动离线扫描，输出 JPG、单页 PDF、JSON，确认圆角后附加透明 PNG。")
    p.add_argument("input", nargs="+", type=Path, help="图片或文件夹，可多选")
    p.add_argument(
        "-o", "--out", type=Path, default=Path("output"), help="输出目录或单张的 .jpg / .png / .pdf 文件名"
    )
    p.add_argument("--report", type=Path, help="单张指定 .json，批量指定目录")
    p.add_argument("--mode", choices=["color", "bw"], default="color")
    p.add_argument("--paper", choices=["a4", "raw"], default="a4")
    p.add_argument("--enhance", "--enhancement-level", dest="enhancement_level", type=int, choices=range(5), default=2,
                   help="增强档位 0–4，默认 2。0 关闭增强，4 为强力增强。")
    p.add_argument("--version", action="version", version=VERSION)
    args = p.parse_args(argv)
    try:
        plan = jobs(args.input, args.out, args.report)
    except (OSError, ValueError) as e:
        p.error(str(e))
    failed = False
    for job in plan:
        try:
            png = args.out if args.out.suffix.lower() == '.png' and not args.out.is_dir() else None
            doc = scan_one(*job, args.mode, args.paper, png=png, enhancement_level=args.enhancement_level)
            print(json.dumps(doc, ensure_ascii=False), flush=True)
        except (ValueError, RuntimeError, OSError, cv2.error, Image.DecompressionBombError) as e:
            failed = True
            print(f"处理失败 {job[0]}，{e}", file=sys.stderr)
    return 2 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())

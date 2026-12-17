"""在卡片局部坐标下测量圆角。只处理与拍摄背景相连的弧线外部。"""
import cv2
import numpy as np


# 短边归一到 1200，以 x-y 为索引，沿 (1,1) 穿过圆角和两侧直边。
_SHORT = 1200
_DIAG = np.arange(-136, 137, dtype='float32')
_DEPTH = np.arange(-16, 65, dtype='float32')[:, None]


def _arc(gray, to_corner):
    x = np.maximum(_DIAG, 0) + _DEPTH
    y = np.maximum(-_DIAG, 0) + _DEPTH
    coords = cv2.perspectiveTransform(np.dstack([x, y]), np.linalg.inv(to_corner))
    h, w = gray.shape
    if (coords.min() < 0 or coords[..., 0].max() >= w - 1 or coords[..., 1].max() >= h - 1):
        return None
    band = cv2.remap(gray, coords, None, cv2.INTER_LINEAR).astype('float32')
    band = cv2.GaussianBlur(band, (5, 3), 0)
    outside = np.median(band[:9], axis=0)
    inside = np.percentile(band[-22:], 65, axis=0)
    amplitude = inside - outside
    if np.mean((amplitude > 52) & (inside > 115)) < .88:
        return None

    # 找从桌面进入卡片的第一条连续亮边，避免跟随内侧印刷线。
    level = (band - outside) / np.maximum(amplitude, 1)
    hit = level >= .50
    first = np.argmax(hit[:-1] & hit[1:], axis=0).clip(1)
    col = np.arange(len(first))
    low, high = level[first - 1, col], level[first, col]
    crossing = _DEPTH[first, 0] - np.clip((high - .50) / np.maximum(high - low, .01), 0, 1)
    # 深度是 min(x,y)，在角平分线上有折点。先转到 (x+y)/2 再平滑，
    # 否则对称圆弧中央会被滤波器推成一个小尖点。
    half_gap = abs(_DIAG) * .5
    middle = cv2.medianBlur((crossing + half_gap)[None].astype('float32'), 5)[0]
    edge = middle - half_gap
    left, top = np.median(edge[:25]), np.median(edge[-25:])
    if max(abs(left), abs(top)) > 8:
        return None
    dx = np.maximum(_DIAG, 0) - left
    dy = np.maximum(-_DIAG, 0) - top
    # (x-r)²+(y-r)²=r²。在弧线中部估计半径，再用整条弧和两边切线验证。
    a, b = dx + edge, dy + edge
    center = np.abs(dx - dy) < 12
    radius = np.median((a + b + np.sqrt(2 * np.maximum(a*b, 0)))[center])
    if not 30 <= radius <= 108:
        return None
    gap = np.abs(dx - dy)
    arc = radius - (dx + dy + np.sqrt(np.maximum(2 * radius**2 - gap**2, 0))) / 2
    expected = np.where(gap < radius, arc, -np.minimum(dx, dy))
    reliable = (np.abs(edge - expected) < max(2.5, .055 * radius)) & (amplitude > 45)
    if reliable.mean() < .90 or reliable[gap < radius * .75].mean() < .90:
        return None
    # 弧线外部应持续接近桌面颜色，不能越过一段已进入卡片的亮区。
    exterior = _DEPTH < expected - 5
    if np.mean(level[exterior] > .42) > .025:
        return None
    # 采用实测边界，约束局部异常值，羽化宽度随边缘模糊程度调整。
    width = np.sum((level > .14) & (level < .86) & (np.abs(_DEPTH - edge) < 7), axis=0)
    blur = float(np.clip(np.median(width) * .5, .45, 4.5))
    measured = cv2.GaussianBlur(middle[None], (7, 1), 1.35)[0] - half_gap
    measured = np.clip(measured, expected - 3, expected + 3)
    if blur > 3:
        # 低分辨率照片中单个像素会被放大数倍，按实测模糊宽度平滑边界偏差。
        residual = (measured - expected)[None]
        measured = expected + cv2.GaussianBlur(residual, (0, 1), 1.6 * blur)[0]
    return float(radius), to_corner, measured, blur


def detect(gray, quad, ratio):
    """至少三个角都有相似半径才启用。证据不足的角始终保留原样。"""
    if not 1.45 <= max(ratio, 1 / ratio) <= 1.80:
        return {}
    w, h = _SHORT * max(1, ratio), _SHORT * max(1, 1 / ratio)
    corners = {}
    for k in range(4):
        width, height = (w, h) if k % 2 == 0 else (h, w)
        dst = np.float32([[0, 0], [width, 0], [width, height], [0, height]])
        matrix = cv2.getPerspectiveTransform(np.roll(quad, -k, axis=0), dst)
        arc = _arc(gray, matrix)
        if arc is not None:
            corners[k] = arc
    if len(corners) < 3:
        return {}
    radius = np.median([a[0] for a in corners.values()])
    good = {k: a for k, a in corners.items() if abs(a[0] - radius) < .25 * radius}
    return good if len(good) >= 3 else {}


def aspect_scale(corners):
    """估算横向伸缩量。若弧线测量不一致，沿用原透视比例。"""
    if len(corners) != 4:
        return 1.
    scales = []
    for k, (radius, _, edge, blur) in corners.items():
        if radius < 46 or blur > 3:
            return 1.
        # 圆弧两翼到两条切线的距离可独立推算半径，伸缩后两翼应给出相同答案。
        x = np.maximum(_DIAG, 0) + edge - np.median(edge[:25])
        y = np.maximum(-_DIAG, 0) + edge - np.median(edge[-25:])
        if k % 2:
            x, y = y, x
        wing = (abs(_DIAG) > .18 * radius) & (abs(_DIAG) < .64 * radius)
        a, b = wing & (x > y), wing & (y > x)
        if min(a.sum(), b.sum()) < 12:
            return 1.
        low, high = .88, 1.12
        for _ in range(11):
            scale = (low + high) / 2
            radii = scale * x + y + np.sqrt(np.maximum(2 * scale * x * y, 0))
            if np.median(radii[a]) > np.median(radii[b]):
                high = scale
            else:
                low = scale
        scales.append(scale)
    factor = float(np.median(scales))
    if not .02 <= abs(factor - 1) <= .075 or np.ptp(scales) > .055:
        return 1.
    if any((s - 1) * (factor - 1) <= 0 for s in scales):
        return 1.
    return factor


def straighten_ends(offsets, side, corners, short):
    """两侧直边分别拉到切点，避免把圆弧误当作两道弯曲的纸边拉伸。"""
    for k, view in ((side, offsets), ((side + 1) % 4, offsets[::-1])):
        if k not in corners:
            continue
        radius = corners[k][0] * short / _SHORT
        start, stop = round(radius * 1.12), round(radius * 1.5)
        level = np.median(view[start:stop])
        weight = np.clip((stop - np.arange(stop)) / (stop - start), 0, 1)
        view[:stop] += weight * (level - view[:stop])


def exterior_masks(corners, source, start, height, width):
    """用与成品完全相同的逆映射定位弧外背景。返回仅覆盖角部的小块。"""
    for k, (radius, matrix, edge, blur) in corners.items():
        size = round((radius + 24) * min(height, width) / _SHORT)
        y = 0 if k < 2 else height - size
        x = 0 if k in (0, 3) else width - size
        a, b = max(y, start), min(y + size, start + len(source))
        if a >= b:
            continue
        points = source[a-start:b-start, x:x+size]
        u, v = cv2.split(cv2.perspectiveTransform(points, matrix))
        diagonal = u - v
        depth = np.minimum(u, v)
        threshold = np.interp(diagonal, _DIAG, edge)
        # 过渡带按实测模糊宽度收尾，不沿直边继续漂白。
        fade = np.clip((radius + 14 - abs(diagonal)) / 14, 0, 1)
        alpha = np.clip((threshold + blur * 1.35 - depth) / max(.7, blur * .65), 0, 1)
        yield (slice(a, b), slice(x, x+size)), (alpha * fade).astype('float32')


def soften_fringe(band):
    """仅补偿由外向内逐渐变亮的窄条混色。跳变、墨线和饱和彩印保留。"""
    rgb = band.astype('float32')
    gray = rgb.mean(axis=2)
    paper = np.median(gray[-4:], axis=0)
    slope = np.diff(gray, axis=0)
    safe = (
        (paper > 165) & (gray[0] > 96) & (paper - gray[0] > 26)
        & (gray[-4:].std(axis=0) < 9) & (slope.min(axis=0) > -7)
        & (slope.max(axis=0) < 55) & (np.ptp(rgb, axis=2).max(axis=0) < 48)
    )
    # 宽而平滑的渐变才是桌面混色。保留紧贴边缘的细线和色块。
    ramp = np.sum(slope > 3, axis=0) >= 3
    valid = safe & ramp
    gain = np.clip(paper - gray, 0, 115) * valid
    band[:] = np.uint8(np.clip(rgb + .88 * gain[..., None], 0, 255))

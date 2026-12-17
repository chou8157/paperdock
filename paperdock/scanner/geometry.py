"""纸面定位。模型/分割只给粗框，原始像素的法向剖面决定每一条边。"""

from dataclasses import dataclass, field
import cv2
import numpy as np

if __package__:
    from . import rounded
else:
    import rounded


@dataclass
class Paper:
    quad: np.ndarray
    method: str
    quality: float
    support: list
    clipped: bool = False
    curves: list | None = None
    corners: dict = field(default_factory=dict)
    aspect_scale: float = 1.


def frame(w, h):
    return np.float32([[0, 0], [w - 1, 0], [w - 1, h - 1], [0, h - 1]])


def sides(q):
    return np.roll(q, -1, 0) - q


def valid(q, w, h):
    if not np.isfinite(q).all() or not cv2.isContourConvex(q.astype("float32")):
        return False
    area = cv2.contourArea(q.astype("float32"), oriented=True) / (w * h)
    v = sides(q)
    lengths = np.linalg.norm(v, axis=1)
    if not 0.055 < area < 1.06 or lengths.min() < 0.08 * min(w, h):
        return False
    if np.max(lengths / np.roll(lengths, 2)) > 2.2:
        return False
    u = v / lengths[:, None]
    return (
        np.max(abs(np.sum(u * np.roll(u, 1, 0), axis=1))) < 0.84 and np.max(abs(q / [w, h] - 0.5)) < 0.61
    )


def proposals(img):
    """亮度、颜色及前景分割候选。优先保留外包凸多边形，不用最小外接矩形代替透视四边形。"""
    h, w = img.shape[:2]
    s = min(1, 440 / max(w, h))
    im = cv2.resize(img, (round(w * s), round(h * s)), interpolation=cv2.INTER_AREA)
    H, W = im.shape[:2]
    lum, a, b = cv2.split(cv2.cvtColor(im, cv2.COLOR_BGR2LAB).astype("float32"))
    masks = []
    for g in (lum, 0.6 * lum - 3 * abs(a - 127) - abs(b - 130) + 80):
        g = cv2.GaussianBlur(np.uint8(np.clip(g, 0, 255)), (5, 5), 0)
        masks.append(cv2.threshold(g, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)[1])
    for f in (0.85, 0.92):
        mask = np.full((H, W), cv2.GC_PR_BGD, np.uint8)
        u, v = max(1, round(H * (1 - f) * 0.5)), max(1, round(W * (1 - f) * 0.5))
        mask[u : H - u, v : W - v] = cv2.GC_PR_FGD
        mask[int(0.36 * H) : int(0.64 * H), int(0.36 * W) : int(0.64 * W)] = cv2.GC_FGD
        cv2.setRNGSeed(123)
        cv2.grabCut(im, mask, None, None, None, 2, cv2.GC_INIT_WITH_MASK)
        masks.append(mask % 2)
    for mask in masks:
        m = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, np.ones((7, 7), np.uint8))
        contours, _ = cv2.findContours(m, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        if not contours:
            continue
        hull = cv2.convexHull(max(contours, key=cv2.contourArea))
        if len(hull) < 4 or not 0.06 < cv2.contourArea(hull) / (W * H) < 0.95:
            continue
        q = cv2.approxPolyN(hull, 4).reshape(4, 2).astype("float32")
        q = (q + 0.5) * [w / W, h / H] - 0.5
        q = np.roll(q, -q.sum(1).argmin(), axis=0)
        if valid(q, w, h):
            yield q


def trace(gray, a, b, radius, scale):
    """动态规划追踪连续纸缘。奖励向内的亮度阶跃及平滑纸边，抑制深色框线。"""
    v = b - a
    n = np.array([-v[1], v[0]]) / np.linalg.norm(v)
    t = np.linspace(0.01, 0.99, 241)
    r = int(radius)
    offsets = np.arange(-r, r + 1)
    xy = a + v * t[None, :, None] + n * offsets[:, None, None]
    strip = cv2.remap(
        gray, xy.astype("float32"), None, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE
    )
    strip = cv2.GaussianBlur(strip.astype("float32"), (5, 5), 1.0)
    step = max(2, round(3 * scale))

    def at(k):
        return strip[np.clip(np.arange(2 * r + 1) + k, 0, 2 * r)]

    near = at(step) - at(-step)
    far = at(3 * step) - at(-3 * step)
    # 线内外都有浅色纸时，内部花框的深色峰不应成为纸面边界。
    score = np.clip(near / 32, 0, 1) * 0.55 + np.clip(far / 42, 0, 1) * 0.32
    score += 0.13 * np.clip((at(3 * step) - 90) / 90, 0, 1)
    score -= np.clip(abs(at(3 * step) - at(2 * step)) / 40, 0, 0.28)
    score -= 0.30 * (abs(offsets[:, None]) / r) ** 1.4
    score[:step] = score[-step:] = -2
    # 累计代价，每个采样位置只允许纸缘平缓变化。
    back = np.empty(score.shape, np.int32)
    prev = score[:, 0].copy()
    jump = max(2, round(3 * scale))
    delta = np.arange(-jump, jump + 1)[:, None]
    wins = np.clip(np.arange(len(prev)) + delta, 0, len(prev) - 1)
    penalty = 0.095 * (delta / scale) ** 2
    for j in range(1, len(t)):
        options = prev[wins] - penalty
        pick = options.argmax(0)
        back[:, j] = wins[pick, np.arange(len(prev))]
        prev = score[:, j] + options.max(0)
    path = np.empty(len(t), np.int32)
    path[-1] = prev.argmax()
    for j in range(len(t) - 1, 0, -1):
        path[j - 1] = back[path[j], j]
    idx = (path, np.arange(len(t)))
    contrast = far[idx]
    support = (near[idx] > 5) & (contrast > 8) & (at(2 * step)[idx] > 90)
    # 估算边缘半高处，减少强对比下梯度被截平造成的位置偏差。
    mid = (at(-step * 2)[idx] + at(step * 2)[idx]) * 0.5
    around = np.arange(-step, step + 1)[:, None]
    band = strip[np.clip(path + around, 0, 2 * r), np.arange(len(t))]
    sub = np.argmin(abs(band - mid), axis=0) - step
    d = path - r + np.where(support, sub, 0)
    robust = cv2.medianBlur(d[None].astype("float32"), 5)
    d = cv2.GaussianBlur(robust, (11, 1), 2)[0]
    return t, d, n, support, float(np.median(contrast))


def intersect(lines):
    coeff = np.array([np.cross(np.r_[a, 1], np.r_[b, 1]) for a, b in lines])
    q = np.cross(np.roll(coeff, 1, 0), coeff)
    if np.min(abs(q[:, 2])) < 1e-6:
        return None
    return q[:, :2] / q[:, 2:3]


def refine(gray, q, method):
    h, w = gray.shape
    scale = np.clip(max(h, w) / 2200, 0.55, 2.5)
    lines = []
    for a, b in zip(q, np.roll(q, -1, 0)):
        t, d, n, ok, _ = trace(gray, a, b, round(83 * scale), scale)
        if ok.mean() < 0.23:
            return None
        fit = np.polyfit(t[ok], d[ok], 1)
        # 曲边的端点优先服从两端，避开圆角和折页的少量噪声。
        err = d - np.polyval(fit, t)
        p = []
        for end in (0, 1):
            region = ok & (abs(t - end) < 0.14)
            correction = np.median(err[region]) if region.sum() >= 8 else 0
            # 角部受阴影干扰，只有零散的边缘支持时，用相邻连续段向外保护纸边。
            distance = abs(t - end)
            near = distance < 0.10
            inner = (distance >= .10) & (distance < .18)
            if ok[near].mean() < .65 and ok[inner].mean() > .62:
                adjacent = np.median(err[inner & ok])
                correction += np.clip(adjacent - correction, -14 * scale, 0)
            p.append(a + (b - a) * end + n * (np.polyval(fit, end) + correction))
        lines.append(p)
    q = intersect(lines)
    if q is None or not valid(q, w, h):
        return None
    strength = []
    contrasts = []
    curves = []
    for a, b in zip(q, np.roll(q, -1, 0)):
        t, d, n, ok, contrast = trace(gray, a, b, max(14, round(30 * scale)), scale)
        strength.append(round(float(ok.mean()), 3))
        contrasts.append(contrast)
        curves.append((t, d, n))
    if min(strength) < 0.27 or np.mean(strength) < 0.62 or np.median(contrasts) < 12:
        return None
    # 外侧在花框宽度以外又变回纸色，是“内框被当成纸边”的信号。
    # 对贴满照片的边界保守处理，不把复制产生的亮带判作真实背景。
    paper_sides = 0
    for a, v, (ts, d, n) in zip(q, sides(q), curves):
        xy = a + v * ts[:, None] + n * d[:, None]
        probes = xy[None] + np.array([-80, -65, -50, 16])[:, None, None] * scale * n
        strip = cv2.remap(
            gray, probes.astype("float32"), None, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE
        )
        outside = np.max(strip[:3], axis=0).astype(float)
        if np.mean(outside > strip[3].astype(float) - 8) > 0.63:
            paper_sides += 1
    if paper_sides >= 2:
        return None
    clipped = bool(np.any(q < 0) or np.any(q > [w - 1, h - 1]))
    score = 0.60 * np.mean(strength) + 0.20 * min(strength) + 0.20 * min(1, np.median(contrasts) / 42)
    return Paper(q.astype("float32"), method, float(score), strength, clipped, curves)


def document(img):
    h, w = img.shape[:2]
    fallback = Paper(frame(w, h), "full_frame", 0.18, [])
    if min(w, h) < 95 or max(w, h) > min(w, h) * 30:
        return fallback
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    if gray.std() < 3:
        return fallback
    candidates = []
    for q in proposals(img):
        found = refine(gray, q, 'opencv_segmentation+edge')
        if found:
            candidates.append(found)
    if not candidates:
        return fallback
    best = max(candidates, key=lambda p: p.quality + 0.28 * cv2.contourArea(p.quad) / (w * h))
    if best.quality < 0.60 or (
        cv2.contourArea(best.quad) > 0.81 * w * h
        and np.median(np.hstack([gray[0], gray[-1], gray[:, 0], gray[:, -1]])) > 135
    ):
        return fallback
    if not best.clipped and min(best.support) >= .72:
        ratio, calibrated = _projection(best.quad, w, h)
        if 1.45 <= max(ratio, 1 / ratio) <= 1.80:
            # 卡片的切线交点可能被贴边的印刷线带偏，用四边中段拟合独立的测量坐标。
            lines = []
            for a, v, (ts, d, n) in zip(best.quad, sides(best.quad), best.curves):
                mid = (ts > .19) & (ts < .81)
                fit = np.polyfit(ts[mid], d[mid], 1)
                lines.append((a + n * fit[1], a + v + n * fit.sum()))
            tangents = intersect(lines)
            if tangents is not None and valid(tangents, w, h):
                best.corners = rounded.detect(gray, np.float32(tangents), ratio)
            if not best.corners:
                best.corners = rounded.detect(gray, best.quad, ratio)
            if not calibrated and np.linalg.norm(sides(best.quad), axis=1).min() >= 650:
                best.aspect_scale = rounded.aspect_scale(best.corners)
    return best


def _projection(q, w, h):
    # 正交消失方向推算焦距。接近正拍时焦距不稳定，回到接近手机主摄视角的先验。
    H = cv2.getPerspectiveTransform(frame(2, 2), np.float32(q - [w / 2, h / 2]))
    x, y = H[:, :2].T
    size = max(w, h)
    den = x[2] * y[2]
    f2 = -np.dot(x[:2], y[:2]) / den if abs(den) > 1e-6 else -1
    calibrated = (0.45 * size) ** 2 < f2 < (1.8 * size) ** 2
    f = np.sqrt(f2) if calibrated else 0.92 * size
    return float(np.linalg.norm(x * [1, 1, f]) / np.linalg.norm(y * [1, 1, f])), calibrated


def proportions(q, w, h):
    return _projection(q, w, h)[0]


def line_field(gray, baseline=0.0, text_axis=False):
    """估计各列的横向位移。转置传入即可估计各行纵向位移，外边不移动。"""
    h, w = gray.shape
    axis = np.linspace(0, 1, 81)
    zero = np.zeros_like(axis)
    anchors = {0: zero, 1: zero}
    if text_axis:
        # 文字行优先，只允许页边的长线微调，正文仍服从文字投影。
        common = np.tan(np.radians(baseline)) * (axis - 0.5) * h / w
        anchors.update({0.19: common, 0.81: common})
    lines = cv2.createLineSegmentDetector().detect(np.ascontiguousarray(gray))[0]
    if lines is not None:
        x, y, u, v = lines.reshape(-1, 4).T
        length = abs(y - v) / h
        slope = (u - x) / np.where(length > 0, v - y, 1)
        pos = (x + u) / (2 * w)
        mid = (y + v) / (2 * h)
        keep = (length > 0.09) & (abs(slope) < 0.037) & (abs(pos - 0.5) < 0.48)
        for i in np.flatnonzero(keep)[np.argsort(-length[keep])]:
            p = float(pos[i])
            if text_axis and 0.15 < p < 0.85:
                continue
            if min(abs(p - a) for a in anchors) < 0.026:
                continue
            near = keep & (abs(pos - p) < 0.013)
            delta = axis[:, None] - mid[near]
            # 跨过半页的连续线段才可作基准，排除签名和证件照的短边。
            if np.mean((abs(delta) < length[near] / 2).any(1)) < 0.47:
                continue
            weights = np.exp(-0.5 * (delta / 0.155) ** 2) * length[near]
            gradient = (weights @ slope[near]) / weights.sum(1)
            displacement = np.cumsum(gradient) * h / (w * (len(axis) - 1))
            anchors[p] = displacement - displacement[len(axis) // 2]
    keys = sorted(anchors)
    profiles = np.stack([anchors[k] for k in keys], axis=1)
    # 限制相邻列局部伸缩，过近或互相矛盾的引导线不参与校正。
    if (abs(np.diff(profiles, axis=1)) > 0.115 * np.diff(keys)).any():
        if text_axis:
            return np.float32(common[:, None] * np.clip(np.minimum(axis, 1 - axis) / 0.12, 0, 1))
        return np.zeros((len(axis), len(axis)), np.float32)
    return np.float32([np.interp(axis, keys, row) for row in profiles])


def straightening(preview_gray, turn, angle):
    gray = np.rot90(preview_gray, turn // 90)
    sideways = bool(turn % 180)
    dx = line_field(gray, -angle, sideways)
    dy = line_field(gray.T, angle, not sideways).T
    return np.dstack([dx, dy])


def shadow_edge(gray, border, n, offsets, step):
    """针对深色背景复核边缘，减少纸角阴影让粗网格漏掉的窄条背景。"""
    radius = max(5, round(5 * step))
    shifts = np.arange(-radius, radius + 1)[:, None]
    probe = border[None] + n * (offsets + shifts)[..., None]
    band = cv2.remap(gray, np.float32(probe), None, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
    band = cv2.blur(np.float32(band), (5, 1))
    gradient = band[2:] - band[:-2]
    peak = gradient.argmax(0)
    idx = np.arange(len(offsets))
    # 只接受纸外接近黑色、跃迁清楚且与粗定位相近的位置。浅色背景保留原解。
    valid = (band[0] < 45) & (band[peak, idx] < 48) & (gradient[peak, idx] > 36)
    correction = np.where(valid, np.maximum(0, peak + 1 - radius), 0).astype("float32")
    return offsets + cv2.medianBlur(correction[None], 5)[0]


def rectify(img, paper, turn=0, field=None, preview=False, masks=None):
    h, w = img.shape[:2]
    q = paper.quad
    ratio = proportions(q, w, h) * paper.aspect_scale if paper.curves else w / h
    size = int(np.clip(np.linalg.norm(sides(q), axis=1).max() + 1, 2400, 4800))
    if preview:
        size = 1500
    W, H = (size, round(size / ratio)) if ratio >= 1 else (round(size * ratio), size)
    W, H = max(1, W), max(1, H)
    if not paper.curves:
        return np.ascontiguousarray(
            np.rot90(cv2.resize(img, (W, H), interpolation=cv2.INTER_CUBIC), -turn // 90)
        )
    # 在原图坐标里沿四条曲边修正逆透视映射。只插值一次，防止小字二次模糊。
    inv = cv2.getPerspectiveTransform(frame(W, H), q)
    out = np.empty((H, W, 3), np.uint8)
    step = np.clip(max(h, w) / 2300, 0.65, 2.0)
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    adjustments = []
    for i, (ts, d, n) in enumerate(paper.curves):
        a = q[i]
        v = sides(q)[i]
        b = frame(W, H)[i]
        u = sides(frame(W, H))[i]
        length = (W, H)[i % 2]
        border = cv2.perspectiveTransform(
            np.float32(b + np.linspace(0, 1, length)[:, None] * u).reshape(-1, 1, 2), inv
        )[:, 0]
        t = (border - a) @ v / (v @ v)
        offsets = shadow_edge(gray, border, n, np.interp(t, ts, d), step)
        rounded.straighten_ends(offsets, i, paper.corners, min(W, H))
        offsets += min(1.5, 1.3 * step)
        adj = np.float32(offsets[:, None] * n)
        adjustments.append(adj if i < 2 else adj[::-1].copy())
    top, right, bottom, left = adjustments
    for y in range(0, H, 256):
        yy, xx = np.mgrid[y : min(H, y + 256), :W].astype("float32")
        if field is not None:
            # 在同一个逆映射内完成转正、折页和表格长线校正，不再次采样原图。
            norm = field.shape[0] - 1
            shift = cv2.remap(field, xx * (norm / (W - 1)), yy * (norm / (H - 1)), cv2.INTER_LINEAR)
            xx += shift[..., 0] * (W - 1)
            yy += shift[..., 1] * (H - 1)
        source = cv2.perspectiveTransform(np.dstack([xx, yy]), inv)
        v = (yy / (H - 1))[..., None]
        u = (xx / (W - 1))[..., None]
        stop = y + len(yy)
        source += top * (1 - v) ** 2 + bottom * v**2
        source += left[y:stop, None] * (1 - u) ** 2 + right[y:stop, None] * u**2
        out[y:stop] = cv2.remap(
            img,
            source,
            None,
            cv2.INTER_CUBIC,
            borderMode=cv2.BORDER_CONSTANT,
            borderValue=(246, 246, 246),
        )
        for key, alpha in rounded.exterior_masks(paper.corners, source, y, H, W):
            # 在增强前消除背景干扰，避免黑色桌面被当作笔画锐化。
            patch = out[key]
            patch[:] = np.rint(patch + (246. - patch) * alpha[..., None])
            if masks is not None:
                masks.append((key, alpha))
        # 画外区域只取邻近底色，不生成文字或图案。
        if paper.clipped:
            outside = (
                (source[..., 0] < 0)
                | (source[..., 0] > w - 1)
                | (source[..., 1] < 0)
                | (source[..., 1] > h - 1)
            )
            if outside.any():
                patch = out[y:stop]
                edge = (
                    cv2.dilate(outside.astype("uint8"), np.ones((15, 15), np.uint8)).astype(bool)
                    & ~outside
                )
                border_color = np.median(patch[edge], 0) if edge.any() else [230, 230, 230]
                patch[outside] = border_color
    # 软边的过渡像素在增强后容易形成一圈暗线。仅对同步变暗的外侧几行补偿照度。
    for i in range(4):
        if paper.corners:
            rounded.soften_fringe(out[:16])
        band = out[:14].astype("float32")
        ref = np.median(band[7:14], axis=0)
        lum = band.mean(2)
        ref_lum = ref.mean(1)
        # 内侧存在笔画、色带等内容时不处理。补偿系数来自长条带均值。
        safe = (ref_lum > 125) & (lum[7:].std(0) < 8) & (np.ptp(ref, axis=1) < 36)
        diff = np.clip(ref_lum - lum[:6], 0, 70) * safe
        correction = cv2.blur(diff.astype("float32"), (31, 1))
        out[:6] = np.uint8(np.clip(band[:6] + correction[..., None] * 0.92, 0, 255))
        out = np.rot90(out)
    return np.ascontiguousarray(np.rot90(out, -turn // 90))


def skew(gray):
    """从文字大小的连通域中寻找水平投影最集中的角度，返回角度和峰值强度。"""
    h, w = gray.shape
    if min(w, h) < 80:
        return None, 0
    g = gray[round(h * 0.08) : round(h * 0.92), round(w * 0.08) : round(w * 0.92)]
    h, w = g.shape
    ink = (
        (g.astype("float32") < cv2.GaussianBlur(g, (0, 0), 5).astype("float32") - 35) & (g < 168)
    ).astype("uint8")
    _, labels, stats, _ = cv2.connectedComponentsWithStats(ink, connectivity=8)
    _, _, bw, bh, a = stats.T
    keep = (bh > h * 0.005) & (bh < h * 0.068) & (bw / bh < 6) & (bw > 1) & (a > 8)
    if keep.sum() < 24:
        return None, 0
    p = np.float32(keep[labels])
    z = cv2.resize(p, (192, h), interpolation=cv2.INTER_AREA)
    scores = []
    angles = np.arange(-2.0, 2.001, 0.05)
    for theta in angles:
        slope = np.tan(np.deg2rad(theta))
        sh = np.float32([[1, 0, 0], [-slope * w / 192, 1, slope * w / 2 + 60]])
        proj = cv2.warpAffine(z, sh, (192, h + 120), flags=cv2.INTER_LINEAR).sum(1)
        scores.append(np.var(cv2.GaussianBlur(proj, (1, 11), 2)))
    return round(float(angles[np.argmax(scores)]), 2), round(
        float(max(scores) / np.median(scores) - 1), 3
    )

"""无生成式重绘的纸面光照、彩色内容和细节处理。"""

import cv2
import numpy as np


def light_map(img):
    h, w = img.shape[:2]
    s = min(1, 520 / max(w, h))
    small = cv2.resize(img, (max(2, round(w * s)), max(2, round(h * s))), interpolation=cv2.INTER_AREA)
    y = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY).astype("float32")
    colors = small.astype("float32") - y[..., None]
    spread = np.ptp(small, axis=2)
    bright = (y >= np.percentile(y, 60)) & (spread < 38)
    cast = np.median(colors[bright], 0) if bright.any() else np.zeros(3)
    cast = np.float32(np.clip(cast, -15, 15))
    # 闭运算跨过笔画，二次带权平滑降低照片、彩印、深色表头对照明的影响。
    upper = cv2.morphologyEx(y, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (13, 13)))
    typical = np.percentile(upper, 78)
    safe = np.exp(-((np.ptp(colors - cast, axis=2) / 24) ** 2)) * np.clip(
        (y - 0.23 * typical) / 45, 0, 1
    )
    safe *= np.exp(-(((y - upper) / 18) ** 2))

    def smooth(z, r):
        return cv2.GaussianBlur(z, (0, 0), r)

    base = (smooth(upper * safe, 14) + 0.018 * typical) / (smooth(safe, 14) + 0.018)
    fine = (smooth(upper * safe, 3.8) + 0.15 * base) / (smooth(safe, 3.8) + 0.15)
    field = 0.78 * fine + 0.22 * base
    field = np.clip(field, max(48, typical * 0.32), 255)
    # 估计局部色温。只允许低饱和、连续且明亮的纸面参与，防止章印染色。
    weight = safe * np.clip((y - 110) / 65, 0, 1) * np.clip((36 - spread.astype("float32")) / 18, 0, 1)
    casts = (smooth(colors * weight[..., None], 13) + 0.16 * cast) / (
        smooth(weight, 13)[..., None] + 0.16
    )
    casts = np.clip(casts, -20, 20).astype("float32")
    return cv2.resize(field.astype("float32"), (w, h), interpolation=cv2.INTER_CUBIC), cv2.resize(
        casts, (w, h)
    )


def corner_light(img, gray, field, tone):
    """只在大范围暗角内补光。孤立笔画、彩色印刷和高反差细节不作空白抹除。"""
    side = round(min(gray.shape) * 0.09)
    if side < 48:
        return
    fade = np.clip((1 - np.arange(side, dtype="float32") / side) * 3, 0, 1)
    for k in range(4):
        a, g, f, t = [np.rot90(z, k)[:side, :side] for z in (img, gray, field, tone)]
        if np.percentile(f, 15) > 165:
            continue
        # 阴影呈大片连续变化。双边滤波尽量不跨过折痕，保留其两侧的明暗关系。
        guide = cv2.bilateralFilter(g, 13, 19, 5)
        neutral = np.clip((32 - np.ptp(a.astype("float32"), axis=2)) / 18, 0, 1)
        dark = np.clip((164 - f) / 54, 0, 1) * np.clip((145 - guide) / 58, 0, 1)
        unprinted = np.clip((g - guide + 19) / 16, 0, 1) * np.clip((guide - 19) / 25, 0, 1)
        # 局部明显比邻域暗时优先保留深色印刷，不能因整片位于阴影而漂白。
        surround = cv2.GaussianBlur(g, (0, 0), 6)
        unprinted *= np.clip((g - surround + 25) / 15, 0, 1)
        strength = neutral * dark * unprinted * fade[:, None] * fade
        t += strength * np.maximum(0, 239 + 1.4 * (g - guide) - t)


def enhance(img, faces=(), bw=False):
    h, w = img.shape[:2]
    field, cast = light_map(img)
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY).astype("float32")
    # 对低饱和背景提高对比度，保留浮雕、细网纹和小字。
    gain = np.clip(245 / field, 0.93, 3.0)
    # 暗角的噪声经除法放大，沿平滑区域降噪。用局部亮度上界补偿折角阴影。
    dark = np.clip((gain - 1.4) / 0.65, 0, 1)
    if dark.max() > 0.2:
        guide = cv2.bilateralFilter(gray, 7, 14, 3)
        gray += dark * (guide - gray)
        local = cv2.GaussianBlur(guide, (0, 0), 3.5)
        protection = np.clip((gray - local + 25) / 20, 0, 1)
        correction = np.clip((field - local) / np.maximum(local, 35), 0, 0.75)
        gain *= 1 + dark * protection * correction * 0.9
    flat = gray * gain
    detail = flat - cv2.GaussianBlur(flat, (0, 0), 1.35)
    lowpass = cv2.GaussianBlur(flat, (0, 0), 4.2)
    ink = np.clip((242 - flat) / 100, 0, 1)
    tone = flat - ink * np.minimum(flat * 0.38, 30)
    # 加深窄的印刷笔画，低对比纸纹、照片和大块彩色区域受保护。
    stroke = np.clip((-detail - 5) / 20, 0, 1) * np.clip((lowpass - 160) / 55, 0, 1)
    tone += np.clip(1.13 * detail + 0.32 * (flat - lowpass), -44, 22) - stroke * 27
    tone = np.minimum(tone, 249 + np.clip((tone - 249) * 0.28, 0, 6))
    corner_light(img, gray, field, tone)
    if bw:
        return np.uint8(np.clip((tone - 139) * 2.4 + 121, 0, 255))
    # 人像保护只作用于颜色增益，不回混整块原始 RGB。
    # 回混原始像素会让人脸椭圆与纸面增强结果形成可见的暗边，像凭空套上黑圈。
    face_mask = np.zeros((h, w), np.float32)
    for x, y, fw, fh in faces:
        center = (round(x + 0.5 * fw), round(y + 0.55 * fh))
        cv2.ellipse(face_mask, center, (max(1, round(fw * 0.97)), max(1, round(fh * 1.24))), 0, 0, 360, 1, -1)
    if len(faces):
        small = cv2.resize(face_mask, (max(1, w // 8), max(1, h // 8)), interpolation=cv2.INTER_AREA)
        face_mask = cv2.resize(
            cv2.GaussianBlur(small, (0, 0), max(1, min(w, h) / 800)),
            (w, h),
            interpolation=cv2.INTER_CUBIC,
        )
        face_mask = np.clip(face_mask, 0, 1)
    result = np.empty_like(img)
    for start in range(0, h, 384):
        rows = slice(start, start + 384)
        a = img[rows].astype("float32")
        g = gray[rows, :, None]
        chroma = a - g - cast[rows] * np.clip(g / 185, 0, 1) * 0.85
        saturation = np.ptp(chroma, axis=2, keepdims=True)
        # 淡章、彩签保持色差，鲜艳照片限制增益，避免红通道溢出。
        vivid = np.clip((saturation - 12) / 75, 0, 1)
        factor = np.clip(1.20 * gain[rows, :, None], 1.15, 1.68) - 0.24 * vivid
        # 人像区域只把颜色增益降到接近原始色彩，亮度仍沿用统一的纸面增强结果。
        # 这样不会在椭圆掩膜边缘形成一圈不同亮度的边界。
        protection = face_mask[rows, :, None] * np.clip((246 - g) / 65, 0, 1)
        factor -= protection * np.clip(factor - 1.0, 0, None)
        out = tone[rows, :, None] + chroma * factor
        result[rows] = np.uint8(np.clip(out + 0.5, 0, 255))
    return result

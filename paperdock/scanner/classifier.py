"""本地四向分类。仅读取项目附带的权重，无 OCR 文字重建、外部服务或子进程。"""
import hashlib
from functools import lru_cache
from pathlib import Path
from threading import Lock

import cv2
import numpy as np

MODEL = Path(__file__).resolve().parent / 'models' / 'doc_ori.onnx'
SHA256 = 'af9a0a4f317ff0709ce752067807f819cb15d883f8ecad89f28df1c6ee2d9c92'
_lock = Lock()


@lru_cache(maxsize=1)
def load_network():
    # 从字节加载，兼容 Windows 上含非英文字符的路径。
    data = MODEL.read_bytes()
    if hashlib.sha256(data).hexdigest() != SHA256:
        raise ValueError('方向模型文件校验失败')
    network = cv2.dnn.readNetFromONNX(np.frombuffer(data, np.uint8))
    network.setPreferableBackend(cv2.dnn.DNN_BACKEND_OPENCV)
    return network


def classify(preview):
    """返回顺时针校正角、方向评分、判断方式。对不确定的画面保留原方向。"""
    height, width = preview.shape[:2]
    if min(height, width) < 24:
        return 0, 0., 'uncertain'
    gray = cv2.cvtColor(preview, cv2.COLOR_BGR2GRAY)
    # 方向模型在无字背景上也可能给出高分，先检查是否存在足够的局部纹理。
    contrast = cv2.absdiff(gray, cv2.GaussianBlur(gray, (0, 0), 2.0))
    if np.count_nonzero(contrast > 18) < max(100, gray.size * .00045):
        return 0, 0., 'uncertain'
    scale = 256 / min(height, width)
    # 短边缩到 256 后取 224 中心；另加整页缩略图，避免跨页中缝或空白占据输入。
    h, w = round(height * scale), round(width * scale)
    y, x = (h-224)//2, (w-224)//2
    center = cv2.resize(preview, (w,h))[y:y+224, x:x+224]
    full = cv2.resize(preview, (224,224))
    mean = np.float32([.485,.456,.406])
    std = np.float32([.229,.224,.225])
    try:
        with _lock:
            net = load_network()
            votes = []
            for patch in (center, full):
                rgb = (patch[..., ::-1].astype('float32') / 255 - mean) / std
                for k in range(4):
                    rotated = np.rot90(rgb, k)
                    net.setInput(np.ascontiguousarray(rotated.transpose((2,0,1))[None]))
                    probabilities = net.forward().reshape(4)
                    # 标签描述纸面当前顺时针偏转量。先撤销测试旋转，再取反作为实际校正角。
                    votes.append(np.roll(probabilities, k))
    except (OSError, ValueError, cv2.error):
        return 0, 0., 'model_unavailable'
    scores = np.mean(votes, axis=0)
    winner = int(scores.argmax())
    agree = np.count_nonzero(np.argmax(votes, axis=1) == winner)
    score = float(scores[winner])
    if not np.isfinite(score) or agree < 6 or score < .53:
        return 0, 0., 'uncertain'
    return (-winner * 90) % 360, score, 'pp_lcnet_doc_ori'


@lru_cache(maxsize=1)
def face_model():
    data = MODEL.with_name('yunet.onnx').read_bytes()
    if hashlib.sha256(data).hexdigest() != 'ebafce4e3c118d6554634be5c27ab333b4c047a9a8c3faf1d7cf93101c22f0f0':
        raise ValueError('人像定位模型文件校验失败')
    return np.frombuffer(data, dtype=np.uint8)


def face_regions(out):
    """只定位，不识别人像身份。None 表示检测器不可用，空列表表示未检出。"""
    h, w = out.shape[:2]
    ratio = min(1, 960 / max(h, w))
    thumbnail = cv2.resize(out, (max(1,round(w * ratio)), max(1,round(h * ratio))))
    h, w = thumbnail.shape[:2]
    thumbnail = cv2.copyMakeBorder(thumbnail, 0, -h % 32, 0, -w % 32, cv2.BORDER_REPLICATE)
    size = (thumbnail.shape[1], thumbnail.shape[0])
    try:
        detector = cv2.FaceDetectorYN_create('onnx', face_model(), np.empty(0, np.uint8), size, .72, .35, 1000)
        faces = detector.detect(thumbnail)[1]
        return [] if faces is None else [tuple(f[:4]/ratio) for f in faces if f[0] < w and f[1] < h]
    except (OSError, ValueError, AttributeError, cv2.error):
        return None

"""默认测试内置虚构样张。可选参数为原图路径及应执行的顺时针转角，写作 照片.jpg=180。"""
from pathlib import Path
from unittest.mock import patch
import os
import sys
import numpy as np

BASE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BASE))
from paperdock.scanner import scan

cases = sys.argv[1:] or [str(BASE/'paperdock/web/certificate.jpg')+'=0']
with patch.dict(os.environ, PATH=''), patch('subprocess.Popen', side_effect=AssertionError('发现外部进程')), patch('socket.socket.connect', side_effect=AssertionError('发现联网请求')):
    for case in cases:
        filename, angle = case.rsplit('=',1)
        img = scan.read_image(Path(filename))
        for k in range(4):
            pixels = np.ascontiguousarray(np.rot90(img, k))
            region = scan.document(pixels)
            turn, strength, method = scan.classify(scan.rectify(pixels, region, 0, preview=True))
            expected = (int(angle) + 90*k) % 360
            print(Path(filename).name, k*90, turn, expected, method, round(strength,3), region.method)
            assert turn == expected and method == 'pp_lcnet_doc_ori'
            assert region.curves
    blank = np.full((380,600,3),245,np.uint8)
    assert scan.classify(blank) == (0,0.,'uncertain')
    assert scan.document(blank).method == 'full_frame'
print(f'{len(cases)*4} rotation checks passed, blank retained')

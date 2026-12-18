# Third-party assets

The two models below are distributed unchanged except for filenames. The loader verifies the SHA-256 digests before inference. No model download is attempted at runtime.

- [PaddlePaddle PP-LCNet document orientation](https://www.modelscope.cn/models/PaddlePaddle/PP-LCNet_x1_0_doc_ori_onnx), `inference.onnx` → `paperdock/scanner/models/doc_ori.onnx`. [Model card](paperdock/scanner/models/MODEL.md), [Apache-2.0](paperdock/scanner/models/LICENSE-2.0.txt). SHA-256 `af9a0a4f317ff0709ce752067807f819cb15d883f8ecad89f28df1c6ee2d9c92`.
- [OpenCV Zoo YuNet](https://github.com/opencv/opencv_zoo/tree/main/models/face_detection_yunet), `face_detection_yunet_2026may.onnx` → `paperdock/scanner/models/yunet.onnx`. [MIT](paperdock/scanner/models/YUNET-LICENSE.txt). SHA-256 `ebafce4e3c118d6554634be5c27ab333b4c047a9a8c3faf1d7cf93101c22f0f0`.

Source users install dependencies from `requirements.txt`. The desktop bundles include Python, Tcl/Tk, NumPy, OpenCV, Pillow, pypdf, typing_extensions and the PyInstaller bootloader. Notices are included in `Contents/Resources/licenses` (macOS) or `_internal/licenses` (Windows). The Tcl and Tk notices are from the Tcl/Tk 8.6 source distributions. Model notices are in `paperdock/scanner/models` alongside the model files.

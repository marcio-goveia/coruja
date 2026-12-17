"""Convert Google's YAMNet .tflite (int8) into the NumPy weights file the app runs.

    uv run --with ai-edge-litert python tools/export_yamnet.py \
        yamnet.tflite src/tapo_c200/data/models/yamnet.npz

yamnet.tflite: Google's YAMNet for LiteRT (Apache-2.0), https://www.kaggle.com/models/google/yamnet
(TFLite "classification" variant, int8; the labels are in a zip appended to the file).

Development tool, run once: the app itself only needs NumPy (see src/tapo_c200/yamnet.py).
Weights keep their int8 values and per-channel scales (the exact numbers of the published
model); biases and the audio front end are stored as float32.
"""

import sys
import zipfile
from pathlib import Path

import numpy as np
from ai_edge_litert.interpreter import Interpreter, OpResolverType


def main() -> None:
    source, target = Path(sys.argv[1]), Path(sys.argv[2])
    interpreter = Interpreter(
        model_path=str(source), experimental_op_resolver_type=OpResolverType.BUILTIN_WITHOUT_DEFAULT_DELEGATES
    )
    interpreter.allocate_tensors()
    tensors = {t["index"]: t for t in interpreter.get_tensor_details()}

    def value(index: int) -> np.ndarray:
        return np.array(interpreter.get_tensor(index))

    def by_name(name: str) -> np.ndarray:
        return value(next(i for i, t in tensors.items() if t["name"] == name))

    out: dict[str, np.ndarray] = {
        "window": by_name("stft/hann_window/sub_2").astype(np.float32),
        "mel_matrix": by_name("mel_spectrogram").astype(np.float32),  # (64, 257)
        "mel_offset": by_name("add").astype(np.float32),  # (64,), added before the log
    }
    kinds: list[str] = []
    strides: list[int] = []
    for op in interpreter._get_ops_details():
        name = op["op_name"]
        if name == "QUANTIZE":  # the log-mel patch is quantized: its range bounds the features
            q = tensors[op["outputs"][0]]["quantization_parameters"]
            scale, zero = float(q["scales"][0]), int(q["zero_points"][0])
            out["feature_range"] = np.array([(-128 - zero) * scale, (127 - zero) * scale], np.float32)
        if name not in ("CONV_2D", "DEPTHWISE_CONV_2D", "FULLY_CONNECTED"):
            continue
        source_t, weights_t, bias_t = (tensors[i] for i in op["inputs"][:3])
        if weights_t["dtype"] != np.int8:  # the float mel filterbank (stored above)
            continue
        output_t = tensors[op["outputs"][0]]
        n = len(kinds)
        weights = value(weights_t["index"])
        scales = weights_t["quantization_parameters"]["scales"].astype(np.float32)
        assert not weights_t["quantization_parameters"]["zero_points"].any()
        bias_scales = bias_t["quantization_parameters"]["scales"].astype(np.float32)
        out[f"w{n}"] = weights.astype(np.int8)
        out[f"s{n}"] = scales
        out[f"b{n}"] = value(bias_t["index"]).astype(np.float32) * bias_scales
        kinds.append({"CONV_2D": "conv", "DEPTHWISE_CONV_2D": "depthwise", "FULLY_CONNECTED": "dense"}[name])
        if name == "FULLY_CONNECTED":
            strides.append(1)
        else:
            strides.append(-(-int(source_t["shape"][1]) // int(output_t["shape"][1])))  # ceil
    out["kinds"] = np.array(kinds)
    out["strides"] = np.array(strides, np.int32)
    with zipfile.ZipFile(source) as archive:
        out["labels"] = np.array(archive.read("yamnet_label_list.txt").decode().splitlines())
    np.savez_compressed(target, **out)
    print(f"{target}: {len(kinds)} layers, {target.stat().st_size // 1024} KiB")


if __name__ == "__main__":
    main()

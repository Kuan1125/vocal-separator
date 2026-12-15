# Third-party code, models and tools / 第三方程式、模型與工具

The app's own code (`native_app.py`, `core.py`, `i18n.py`, `winutil.py`, `tools/`, `test/`) is MIT-licensed (see `LICENSE`).
The separation engine in `engine/` comes from other open-source projects, all under the MIT license:

| Folder / file | Origin | License |
|---|---|---|
| `engine/vr.py`, `engine/lib/` (UVR5 VR architecture) | [RVC-Boss/GPT-SoVITS](https://github.com/RVC-Boss/GPT-SoVITS) `tools/uvr5`, based on [RVC-Project](https://github.com/RVC-Project/Retrieval-based-Voice-Conversion-WebUI), [Anjok07/ultimatevocalremovergui](https://github.com/Anjok07/ultimatevocalremovergui) and [tsurumeso/vocal-remover](https://github.com/tsurumeso/vocal-remover) | MIT |
| `engine/bsroformer.py` | [RVC-Boss/GPT-SoVITS](https://github.com/RVC-Boss/GPT-SoVITS), modified from [ZFTurbo/Music-Source-Separation-Training](https://github.com/ZFTurbo/Music-Source-Separation-Training) | MIT |
| `engine/bs_roformer/` | [lucidrains/BS-RoFormer](https://github.com/lucidrains/BS-RoFormer) | MIT |

## Models (downloaded by `install.bat`, not included in this repository)

| File | Downloaded from | Credit |
|---|---|---|
| `model_bs_roformer_ep_317_sdr_12.9755.ckpt` | [TRvlvr/model_repo](https://github.com/TRvlvr/model_repo) (Ultimate Vocal Remover model repository) | BS-Roformer model trained by viperx |
| `HP2_all_vocals.pth`, `HP5_only_main_vocal.pth`, `VR-DeEchoDeReverb.pth` | [lj1995/VoiceConversionWebUI](https://huggingface.co/lj1995/VoiceConversionWebUI/tree/main/uvr5_weights) | UVR5 VR-architecture models (Ultimate Vocal Remover community) |

The model files are fetched from those hosts on your own computer; their own terms apply.

## Tools installed by `install.bat`

- **FFmpeg** — [BtbN/FFmpeg-Builds](https://github.com/BtbN/FFmpeg-Builds) win64 GPL build (GPL; downloaded separately into `bin/`, not part of this repository).
- **PyTorch** (BSD), **PySide6 / Qt** (LGPL v3), **yt-dlp** (Unlicense), **deno** (MIT), **librosa** (ISC), **NumPy** (BSD), **soundfile** (BSD), **soxr** (LGPL), and the other packages in `requirements.txt`, each under its own license.

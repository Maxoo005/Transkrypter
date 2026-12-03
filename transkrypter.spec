# -*- mode: python ; coding: utf-8 -*-
# Budowanie:  .venv\Scripts\pyinstaller transkrypter.spec --noconfirm
from pathlib import Path

from PyInstaller.utils.hooks import collect_data_files, collect_dynamic_libs

import nvidia

binaries = (
    collect_dynamic_libs("ctranslate2")
    + collect_dynamic_libs("onnxruntime")
    + collect_dynamic_libs("sherpa_onnx")
)
for root in map(Path, nvidia.__path__):
    for sub in ("cublas", "cudnn"):
        bin_dir = root / sub / "bin"
        for dll in bin_dir.glob("*.dll"):
            binaries.append((str(dll), f"nvidia/{sub}/bin"))

datas = collect_data_files("faster_whisper") + collect_data_files("customtkinter")
datas += collect_data_files("tkinterdnd2")
datas.append(("assets/icon.ico", "assets"))
datas.append(("assets/diarization/segmentation.onnx", "assets/diarization"))
datas.append(("assets/diarization/embedding.onnx", "assets/diarization"))

a = Analysis(
    ["main.py"],
    binaries=binaries,
    datas=datas,
    hiddenimports=[],
    excludes=["torch", "matplotlib", "IPython"],
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="Transkrypter",
    icon="assets/icon.ico",
    console=False,
)
coll = COLLECT(exe, a.binaries, a.datas, name="Transkrypter")

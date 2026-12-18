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
datas += collect_data_files("tkinterdnd2") + collect_data_files("docx")
datas += collect_data_files("_sounddevice_data")
binaries += collect_dynamic_libs("_sounddevice_data")
datas.append(("assets/icon.ico", "assets"))
for font in Path("assets/fonts").glob("*"):
    datas.append((str(font), "assets/fonts"))
datas.append(("assets/diarization/segmentation.onnx", "assets/diarization"))
datas.append(("assets/diarization/embedding.onnx", "assets/diarization"))

a = Analysis(
    ["main.py"],
    binaries=binaries,
    datas=datas,
    hiddenimports=["sounddevice", "qrcode", "qrcode.image.pil", "docx"],
    excludes=["torch", "matplotlib", "IPython"],
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="Transkrypt",
    icon="assets/icon.ico",
    console=False,
)
coll = COLLECT(exe, a.binaries, a.datas, name="Transkrypt")

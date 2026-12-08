"""도면변환기.exe 다시 만들기: python src\\build.py"""
import os
import shutil
import PyInstaller.__main__

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
TMP = os.path.join(ROOT, "build_tmp")

excludes = ["matplotlib", "tkinter", "scipy", "pandas", "IPython", "PySide6.QtWebEngineCore",
            "PySide6.Qt3DCore", "PySide6.QtQuick", "PySide6.QtQml", "PySide6.QtMultimedia"]
args = [os.path.join(HERE, "app.py"), "--noconfirm", "--onefile", "--windowed", "--name", "도면변환기",
        "--icon", os.path.join(HERE, "icon.ico"),
        "--add-data", os.path.join(HERE, "icon.ico") + os.pathsep + ".",
        "--distpath", ROOT, "--workpath", TMP, "--specpath", TMP, "--paths", HERE]
for m in excludes:
    args += ["--exclude-module", m]
PyInstaller.__main__.run(args)
shutil.rmtree(TMP, ignore_errors=True)
print("완료:", os.path.join(ROOT, "도면변환기.exe"))

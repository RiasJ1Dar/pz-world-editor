# PyInstaller spec: one file, no console. Build: build_exe\build.cmd
from PyInstaller.utils.hooks import collect_submodules, collect_data_files

ROOT = SPECPATH + "\\.."
hidden = collect_submodules("pzwe") + collect_submodules("mcp", filter=lambda n: not n.startswith("mcp.cli")) + ["server", "win32timezone"]
datas = [(ROOT + "\\app", "app"), (ROOT + "\\pzwe\\data", "pzwe\\data")] + collect_data_files("mcp")

a = Analysis([ROOT + "\\PzWorldEditor.py"], pathex=[ROOT], hiddenimports=hidden, datas=datas,
             excludes=["mcp.cli", "unittest", "pydoc_data", "test"], noarchive=False)
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, a.binaries, a.datas, name="PzWorldEditor", console=False, upx=False,
          icon=SPECPATH + "\\PzWorldEditor.ico", version=SPECPATH + "\\version.txt")

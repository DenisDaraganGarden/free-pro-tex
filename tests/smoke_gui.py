"""Construct the GUI offscreen, populate it, render a screenshot PNG."""
import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, r"D:\04_PROGRAMS_AND_PLUGINS\APPS\TexProxy\src")

from PySide6 import QtWidgets, QtCore  # noqa: E402
from texproxy.gui import MainWindow, _apply_retro  # noqa: E402

app = QtWidgets.QApplication(sys.argv)
_apply_retro(app)

w = MainWindow()
# populate with the real sample folder so the analysis panel has content
w.drop.add_path(r"D:\01_PROJECTS\3DS_MAX\TASHKENT\3D_MAX\NEW_TASHKENT")
w.ed_out.setText(r"D:\04_PROGRAMS_AND_PLUGINS\APPS\TexProxy\dist_out_demo")
w.show()
app.processEvents()
w._analyze()
app.processEvents()

out = sys.argv[1] if len(sys.argv) > 1 else os.path.join(os.environ.get("TEMP", "."), "fpt_gui.png")
pix = w.grab()
ok = pix.save(out)
print("rendered:", ok, out, f"{pix.width()}x{pix.height()}")
print("analysis label:", w.lbl_analysis.text())
print("table rows:", w.tbl.rowCount())

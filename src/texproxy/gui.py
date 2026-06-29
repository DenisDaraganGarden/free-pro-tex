"""FREE PRO TEX - desktop GUI (PySide6). Retro CRT theme + friendly tooltips."""
from __future__ import annotations

import os
import sys
import time

from PySide6 import QtCore, QtGui, QtWidgets

from . import APP_NAME, APP_TAGLINE, __version__
from .settings import Settings, PRESETS
from .scanner import collect_files, analyze, summarize
from .processor import plan_jobs, run, common_root, MANIFEST_NAME


def fmt_size(b: int) -> str:
    f = float(b)
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if f < 1024 or unit == "TB":
            return f"{f:,.1f} {unit}" if unit != "B" else f"{int(f)} B"
        f /= 1024
    return f"{f:.1f} TB"


# --------------------------------------------------------------- worker ---

class RunWorker(QtCore.QThread):
    progress = QtCore.Signal(int, int, dict)
    finished_ok = QtCore.Signal(dict)
    failed = QtCore.Signal(str)

    def __init__(self, settings: Settings):
        super().__init__()
        self._st = settings
        self._cancel = False

    def cancel(self):
        self._cancel = True

    def run(self):
        try:
            m = run(self._st,
                    progress=lambda d, t, r: self.progress.emit(d, t, r),
                    should_cancel=lambda: self._cancel)
            self.finished_ok.emit(m)
        except Exception as e:  # noqa: BLE001
            import traceback
            self.failed.emit(f"{e}\n\n{traceback.format_exc()}")


# ------------------------------------------------------------ drop list ---

class DropList(QtWidgets.QListWidget):
    """Accepts dropped files and folders."""
    changed = QtCore.Signal()

    def __init__(self):
        super().__init__()
        self.setAcceptDrops(True)
        self.setSelectionMode(QtWidgets.QAbstractItemView.ExtendedSelection)
        self.setAlternatingRowColors(True)
        self.setToolTip("Перетащи сюда папку проекта или отдельные текстуры.\n"
                        "Можно и папку, и отдельные файлы вперемешку.")

    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls():
            e.acceptProposedAction()

    def dragMoveEvent(self, e):
        if e.mimeData().hasUrls():
            e.acceptProposedAction()

    def dropEvent(self, e):
        for url in e.mimeData().urls():
            p = url.toLocalFile()
            if p:
                self.add_path(p)
        self.changed.emit()

    def add_path(self, p: str):
        p = os.path.normpath(p)
        for i in range(self.count()):
            if os.path.normcase(self.item(i).text()) == os.path.normcase(p):
                return
        it = QtWidgets.QListWidgetItem(p)
        it.setIcon(self.style().standardIcon(
            QtWidgets.QStyle.SP_DirIcon if os.path.isdir(p)
            else QtWidgets.QStyle.SP_FileIcon))
        self.addItem(it)

    def paths(self) -> list[str]:
        return [self.item(i).text() for i in range(self.count())]


# --------------------------------------------------------------- window ---

class MainWindow(QtWidgets.QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle(f"{APP_NAME} — {APP_TAGLINE} · v{__version__}")
        self.resize(1080, 740)
        self.worker: RunWorker | None = None
        self._records: list[dict] = []
        self._t_start = 0.0
        self.qset = QtCore.QSettings("FreeProTex", "FreeProTex")
        self._build_ui()
        self._load_prefs()

    # ---- UI construction ----
    def _build_ui(self):
        central = QtWidgets.QWidget()
        self.setCentralWidget(central)
        root = QtWidgets.QVBoxLayout(central)
        root.setContentsMargins(16, 14, 16, 14)
        root.setSpacing(10)

        # header
        header = QtWidgets.QHBoxLayout()
        title = QtWidgets.QLabel(APP_NAME)
        title.setObjectName("title")
        sub = QtWidgets.QLabel(f"  {APP_TAGLINE} · УМЕНЬШЕНИЕ ТЕКСТУР БЕЗ ПЕРЕЗАПИСИ ОРИГИНАЛОВ")
        sub.setObjectName("subtitle")
        header.addWidget(title)
        header.addWidget(sub)
        header.addStretch(1)
        root.addLayout(header)

        body = QtWidgets.QHBoxLayout()
        body.setSpacing(12)
        root.addLayout(body, 1)

        # ---- left column: inputs + analysis ----
        left = QtWidgets.QVBoxLayout()
        body.addLayout(left, 3)

        in_box = QtWidgets.QGroupBox("1 · ЧТО УМЕНЬШАЕМ")
        in_l = QtWidgets.QVBoxLayout(in_box)
        self.drop = DropList()
        self.drop.changed.connect(self._on_inputs_changed)
        in_l.addWidget(self.drop, 1)
        btns = QtWidgets.QHBoxLayout()
        b_files = QtWidgets.QPushButton("Добавить файлы…")
        b_folder = QtWidgets.QPushButton("Добавить папку…")
        b_rm = QtWidgets.QPushButton("Убрать")
        b_clear = QtWidgets.QPushButton("Очистить")
        b_files.setToolTip("Выбрать отдельные текстуры.")
        b_folder.setToolTip("Выбрать папку с текстурами целиком.")
        b_rm.setToolTip("Убрать выделенные строки из списка.")
        b_clear.setToolTip("Очистить весь список.")
        b_files.clicked.connect(self._add_files)
        b_folder.clicked.connect(self._add_folder)
        b_rm.clicked.connect(self._remove_selected)
        b_clear.clicked.connect(self._clear_inputs)
        for b in (b_files, b_folder, b_rm, b_clear):
            btns.addWidget(b)
        btns.addStretch(1)
        self.chk_recursive = QtWidgets.QCheckBox("Включая подпапки")
        self.chk_recursive.setToolTip("Искать текстуры и во всех вложенных папках.")
        self.chk_recursive.setChecked(True)
        btns.addWidget(self.chk_recursive)
        in_l.addLayout(btns)
        left.addWidget(in_box, 1)

        an_box = QtWidgets.QGroupBox("2 · ЧТО ВНУТРИ (АНАЛИЗ)")
        an_l = QtWidgets.QVBoxLayout(an_box)
        self.btn_analyze = QtWidgets.QPushButton("Посмотреть, что выбрано")
        self.btn_analyze.setToolTip("Посчитать форматы, размеры и сколько уменьшится.\n"
                                    "Ничего не меняет — только показывает.")
        self.btn_analyze.clicked.connect(self._analyze)
        an_l.addWidget(self.btn_analyze)
        self.tbl = QtWidgets.QTableWidget(0, 4)
        self.tbl.setHorizontalHeaderLabels(["Формат", "Штук", "Объём", "Самая большая"])
        self.tbl.horizontalHeader().setSectionResizeMode(QtWidgets.QHeaderView.Stretch)
        self.tbl.verticalHeader().setVisible(False)
        self.tbl.setEditTriggers(QtWidgets.QAbstractItemView.NoEditTriggers)
        self.tbl.setFixedHeight(180)
        an_l.addWidget(self.tbl)
        self.lbl_analysis = QtWidgets.QLabel("Перетащи файлы/папки и нажми «Посмотреть, что выбрано».")
        self.lbl_analysis.setWordWrap(True)
        self.lbl_analysis.setObjectName("hint")
        an_l.addWidget(self.lbl_analysis)
        left.addWidget(an_box)

        # ---- right column: settings ----
        right = QtWidgets.QVBoxLayout()
        body.addLayout(right, 2)

        set_box = QtWidgets.QGroupBox("3 · НАСКОЛЬКО УМЕНЬШАТЬ")
        sl = QtWidgets.QVBoxLayout(set_box)

        # mode
        self.rb_maxsize = QtWidgets.QRadioButton("Ограничить большую сторону")
        self.rb_maxsize.setToolTip("Самая длинная сторона картинки станет не больше заданной.\n"
                                   "2048 px = «2K» — обычно достаточно для рендера.")
        self.rb_percent = QtWidgets.QRadioButton("Уменьшить на процент")
        self.rb_percent.setToolTip("Сжать до доли от исходного размера (например, 50 %).")
        self.rb_maxsize.setChecked(True)
        self.rb_maxsize.toggled.connect(self._sync_mode)
        sl.addWidget(self.rb_maxsize)

        preset_row = QtWidgets.QHBoxLayout()
        self.preset_group = QtWidgets.QButtonGroup(self)
        preset_tips = {512: "512 пикселей", 1024: "1024 px (1K)",
                       2048: "2048 px (2K) — рекомендуется", 4096: "4096 px (4K)"}
        for p in PRESETS:
            tb = QtWidgets.QToolButton()
            tb.setCheckable(True)
            tb.setText("512" if p == 512 else f"{p // 1024}K")
            tb.setMinimumWidth(54)
            tb.setToolTip(preset_tips[p])
            tb.clicked.connect(lambda _=False, val=p: self.spin_color.setValue(val))
            self.preset_group.addButton(tb)
            preset_row.addWidget(tb)
        preset_row.addStretch(1)
        sl.addLayout(preset_row)

        cr = QtWidgets.QHBoxLayout()
        lbl_col = QtWidgets.QLabel("Цветные текстуры →")
        lbl_col.setToolTip("diffuse / albedo / базовый цвет — то, что видно глазом.")
        cr.addWidget(lbl_col)
        self.spin_color = QtWidgets.QSpinBox()
        self.spin_color.setRange(8, 65536)
        self.spin_color.setValue(2048)
        self.spin_color.setSuffix(" px")
        self.spin_color.setToolTip("Предельная длинная сторона для цветных карт.")
        cr.addWidget(self.spin_color)
        cr.addStretch(1)
        sl.addLayout(cr)

        pr = QtWidgets.QHBoxLayout()
        pr.addWidget(self.rb_percent)
        self.spin_percent = QtWidgets.QDoubleSpinBox()
        self.spin_percent.setRange(1, 100)
        self.spin_percent.setValue(50)
        self.spin_percent.setSuffix(" %")
        self.spin_percent.setEnabled(False)
        self.spin_percent.setToolTip("Во сколько ужать относительно оригинала.")
        pr.addWidget(self.spin_percent)
        pr.addStretch(1)
        sl.addLayout(pr)

        mr = QtWidgets.QHBoxLayout()
        lbl_min = QtWidgets.QLabel("Не мельче")
        lbl_min.setToolTip("Никогда не уменьшать сторону меньше этого значения.")
        mr.addWidget(lbl_min)
        self.spin_min = QtWidgets.QSpinBox()
        self.spin_min.setRange(1, 4096)
        self.spin_min.setValue(32)
        self.spin_min.setSuffix(" px")
        self.spin_min.setToolTip("Защита от слишком маленьких картинок.")
        mr.addWidget(self.spin_min)
        mr.addStretch(1)
        self.chk_pow2 = QtWidgets.QCheckBox("Кратно степени двойки")
        self.chk_pow2.setToolTip("Округлять размер до 512 / 1024 / 2048 …\n"
                                 "Дружелюбно к видеопамяти и мип-уровням.")
        mr.addWidget(self.chk_pow2)
        sl.addLayout(mr)

        sl.addWidget(self._hline())

        # float maps
        flab = QtWidgets.QLabel("Карты с плавающей точкой (EXR / HDR):")
        flab.setObjectName("subhead")
        flab.setToolTip("Рельеф (displacement), карты высот, HDRI-небо.\n"
                        "Самые чувствительные к качеству — по умолчанию не трогаем.")
        sl.addWidget(flab)
        self.rb_float_skip = QtWidgets.QRadioButton("Не трогать — копировать как есть (безопасно)")
        self.rb_float_skip.setToolTip("Копировать EXR/HDR в полном разрешении.\n"
                                      "Displacement и небо не теряют деталей. Рекомендуется.")
        self.rb_float_resize = QtWidgets.QRadioButton("Тоже уменьшать до:")
        self.rb_float_resize.setToolTip("Уменьшать и float-карты.\n"
                                        "Для displacement может снизить детализацию рельефа.")
        self.rb_float_skip.setChecked(True)
        sl.addWidget(self.rb_float_skip)
        frow = QtWidgets.QHBoxLayout()
        frow.addWidget(self.rb_float_resize)
        self.spin_float = QtWidgets.QSpinBox()
        self.spin_float.setRange(8, 65536)
        self.spin_float.setValue(4096)
        self.spin_float.setSuffix(" px")
        self.spin_float.setEnabled(False)
        self.spin_float.setToolTip("Предельная сторона для EXR/HDR, если включено уменьшение.")
        self.rb_float_resize.toggled.connect(self.spin_float.setEnabled)
        self.rb_float_resize.toggled.connect(lambda _: self._update_plan_hint())
        self.rb_float_skip.toggled.connect(lambda _: self._update_plan_hint())
        frow.addWidget(self.spin_float)
        frow.addStretch(1)
        sl.addLayout(frow)

        sl.addWidget(self._hline())

        # encoding + workers
        jr = QtWidgets.QHBoxLayout()
        lbl_jpeg = QtWidgets.QLabel("Качество JPEG")
        lbl_jpeg.setToolTip("1–100. 90 — почти без потерь и заметно легче.\n"
                            "100 — максимум качества, файлы крупнее.")
        jr.addWidget(lbl_jpeg)
        self.spin_jpeg = QtWidgets.QSpinBox()
        self.spin_jpeg.setRange(1, 100)
        self.spin_jpeg.setValue(90)
        self.spin_jpeg.setToolTip("Качество сжатия JPEG.")
        jr.addWidget(self.spin_jpeg)
        jr.addStretch(1)
        lbl_thr = QtWidgets.QLabel("Ядра CPU")
        lbl_thr.setToolTip("Сколько ядер задействовать одновременно.\n0 = все доступные.")
        jr.addWidget(lbl_thr)
        self.spin_workers = QtWidgets.QSpinBox()
        self.spin_workers.setRange(0, 64)
        self.spin_workers.setValue(0)
        self.spin_workers.setToolTip("0 = авто (по числу ядер).")
        jr.addWidget(self.spin_workers)
        sl.addLayout(jr)

        self.chk_overwrite = QtWidgets.QCheckBox("Перезаписывать, если файл уже есть в выходной папке")
        self.chk_overwrite.setToolTip("Если в выходной папке уже лежит файл с таким именем —\n"
                                      "перезаписать его (иначе он будет пропущен).")
        sl.addWidget(self.chk_overwrite)

        right.addWidget(set_box)

        out_box = QtWidgets.QGroupBox("4 · КУДА СОХРАНИТЬ  (оригиналы не трогаются)")
        ol = QtWidgets.QHBoxLayout(out_box)
        self.ed_out = QtWidgets.QLineEdit()
        self.ed_out.setPlaceholderText("Отдельная папка для уменьшенных копий…")
        self.ed_out.setToolTip("Сюда сложатся лёгкие копии. Исходные файлы не меняются.")
        b_out = QtWidgets.QPushButton("Обзор…")
        b_out.setToolTip("Выбрать выходную папку.")
        b_out.clicked.connect(self._pick_output)
        b_open = QtWidgets.QPushButton("Открыть")
        b_open.setToolTip("Открыть выходную папку в Проводнике.")
        b_open.clicked.connect(self._open_output)
        ol.addWidget(self.ed_out, 1)
        ol.addWidget(b_out)
        ol.addWidget(b_open)
        right.addWidget(out_box)
        right.addStretch(1)

        # ---- bottom: run + progress ----
        run_row = QtWidgets.QHBoxLayout()
        self.btn_run = QtWidgets.QPushButton("УМЕНЬШИТЬ  ▶")
        self.btn_run.setObjectName("process")
        self.btn_run.setMinimumHeight(42)
        self.btn_run.setToolTip("Запустить уменьшение в выходную папку.")
        self.btn_run.clicked.connect(self._start)
        self.btn_stop = QtWidgets.QPushButton("Стоп")
        self.btn_stop.setEnabled(False)
        self.btn_stop.setToolTip("Прервать текущую обработку.")
        self.btn_stop.clicked.connect(self._stop)
        run_row.addWidget(self.btn_run, 1)
        run_row.addWidget(self.btn_stop)
        root.addLayout(run_row)

        self.bar = QtWidgets.QProgressBar()
        self.bar.setTextVisible(True)
        root.addWidget(self.bar)
        self.lbl_status = QtWidgets.QLabel("Готов.")
        self.lbl_status.setObjectName("hint")
        root.addWidget(self.lbl_status)

        self.log = QtWidgets.QPlainTextEdit()
        self.log.setReadOnly(True)
        self.log.setMaximumHeight(110)
        self.log.setObjectName("log")
        root.addWidget(self.log)

        # author / credits footer (clickable links)
        self.footer = QtWidgets.QLabel(
            'Инструмент от дизайнера — дизайнерам.   '
            '<b>Denis Daragan</b>, ландшафтный архитектор · студия Not0Not1 ·  '
            '<a href="https://denisdaragan.com">denisdaragan.com</a>  ·  '
            '<a href="https://not0not1.studio">not0not1.studio</a>')
        self.footer.setObjectName("footer")
        self.footer.setOpenExternalLinks(True)
        self.footer.setTextInteractionFlags(QtCore.Qt.TextBrowserInteraction)
        root.addWidget(self.footer)

    def _hline(self):
        f = QtWidgets.QFrame()
        f.setFrameShape(QtWidgets.QFrame.HLine)
        f.setObjectName("rule")
        return f

    # ---- input handlers ----
    def _add_files(self):
        files, _ = QtWidgets.QFileDialog.getOpenFileNames(self, "Выбрать файлы")
        for f in files:
            self.drop.add_path(f)
        self._on_inputs_changed()

    def _add_folder(self):
        d = QtWidgets.QFileDialog.getExistingDirectory(self, "Выбрать папку")
        if d:
            self.drop.add_path(d)
        self._on_inputs_changed()

    def _remove_selected(self):
        for it in self.drop.selectedItems():
            self.drop.takeItem(self.drop.row(it))
        self._on_inputs_changed()

    def _clear_inputs(self):
        self.drop.clear()
        self._on_inputs_changed()

    def _on_inputs_changed(self):
        self._records = []
        self.tbl.setRowCount(0)
        self.lbl_analysis.setText("Состав изменился — нажми «Посмотреть, что выбрано».")

    # ---- analysis ----
    def _analyze(self):
        paths = self.drop.paths()
        if not paths:
            self.lbl_analysis.setText("Сначала добавь файлы или папки.")
            return
        self.lbl_analysis.setText("Сканирую…")
        QtWidgets.QApplication.processEvents()
        files = collect_files(paths, self.chk_recursive.isChecked())
        self._records = analyze(files)
        s = summarize(self._records)
        rows = sorted(s["by_ext"].items(), key=lambda kv: -kv[1]["bytes"])
        self.tbl.setRowCount(len(rows))
        for i, (ext, d) in enumerate(rows):
            self.tbl.setItem(i, 0, QtWidgets.QTableWidgetItem(ext))
            self.tbl.setItem(i, 1, QtWidgets.QTableWidgetItem(str(d["count"])))
            self.tbl.setItem(i, 2, QtWidgets.QTableWidgetItem(fmt_size(d["bytes"])))
            self.tbl.setItem(i, 3, QtWidgets.QTableWidgetItem(f"{d['max_edge']} px"))
        self._update_plan_hint()

    def _update_plan_hint(self):
        if not self._records:
            return
        st = self._gather_settings(for_plan=True)
        root = common_root([r["path"] for r in self._records])
        jobs = plan_jobs(self._records, st, root)
        n_resize = sum(1 for j in jobs if j["action"] == "resize")
        n_copy = sum(1 for j in jobs if j["action"] == "copy")
        n_skip = sum(1 for j in jobs if j["action"] == "skip")
        n_err = sum(1 for j in jobs if j["action"] == "error")
        total_bytes = sum(r["bytes"] for r in self._records if r["ok"])
        skip_txt = f", уже в папке {n_skip}" if n_skip else ""
        self.lbl_analysis.setText(
            f"Всего {len([r for r in self._records if r['ok']])} файлов, {fmt_size(total_bytes)}.  "
            f"Уменьшится {n_resize}, скопируется как есть {n_copy} (вкл. EXR/HDR){skip_txt}, "
            f"ошибок {n_err}.  Оригиналы не изменяются.")

    # ---- settings <-> ui ----
    def _sync_mode(self):
        ms = self.rb_maxsize.isChecked()
        self.spin_color.setEnabled(ms)
        self.spin_percent.setEnabled(not ms)
        self._update_plan_hint()

    def _gather_settings(self, for_plan=False) -> Settings:
        return Settings(
            input_paths=self.drop.paths(),
            output_dir=self.ed_out.text().strip(),
            recursive=self.chk_recursive.isChecked(),
            mode="maxsize" if self.rb_maxsize.isChecked() else "percentage",
            color_max_edge=self.spin_color.value(),
            percentage=self.spin_percent.value(),
            min_size=self.spin_min.value(),
            force_pow2=self.chk_pow2.isChecked(),
            float_policy="resize" if self.rb_float_resize.isChecked() else "skip",
            float_max_edge=self.spin_float.value(),
            jpeg_quality=self.spin_jpeg.value(),
            overwrite=self.chk_overwrite.isChecked(),
            workers=self.spin_workers.value(),
        )

    def _pick_output(self):
        d = QtWidgets.QFileDialog.getExistingDirectory(self, "Выходная папка")
        if d:
            self.ed_out.setText(d)

    def _open_output(self):
        d = self.ed_out.text().strip()
        if d and os.path.isdir(d):
            os.startfile(d)  # noqa: S606 (Windows explorer)

    # ---- run ----
    def _start(self):
        st = self._gather_settings()
        errs = st.validate()
        if errs:
            QtWidgets.QMessageBox.warning(self, APP_NAME, "\n".join("• " + e for e in errs))
            return
        self.log.clear()
        self.bar.setValue(0)
        self.btn_run.setEnabled(False)
        self.btn_stop.setEnabled(True)
        self._t_start = time.time()
        self._save_prefs()
        self.worker = RunWorker(st)
        self.worker.progress.connect(self._on_progress)
        self.worker.finished_ok.connect(self._on_done)
        self.worker.failed.connect(self._on_failed)
        self.worker.start()

    def _stop(self):
        if self.worker:
            self.worker.cancel()
            self.lbl_status.setText("Останавливаю…")
            self.btn_stop.setEnabled(False)

    def _on_progress(self, done, total, r):
        self.bar.setMaximum(total)
        self.bar.setValue(done)
        elapsed = time.time() - self._t_start
        rate = done / elapsed if elapsed > 0 else 0
        eta = (total - done) / rate if rate > 0 else 0
        self.lbl_status.setText(
            f"{done}/{total}  ·  {rate:.1f} файл/с  ·  осталось ~{eta:0.0f}с")
        if r["status"] in ("resize", "error"):
            tag = "ERR " if r["status"] == "error" else "→"
            self.log.appendPlainText(f"{tag} {r['rel']}  {r.get('error','')}")

    def _on_done(self, m):
        self.btn_run.setEnabled(True)
        self.btn_stop.setEnabled(False)
        s = m["summary"]
        saved = s["saved_bytes"]
        pct = (100 * saved / s["orig_bytes"]) if s["orig_bytes"] else 0
        msg = (f"Готово за {m['elapsed_sec']}с.  "
               f"Уменьшено {s.get('resized',0)}, скопировано {s.get('copied',0)}, "
               f"пропущено {s.get('skipped',0)}, ошибок {s.get('error',0)}.\n"
               f"Размер: {fmt_size(s['orig_bytes'])} → {fmt_size(s['new_bytes'])}  "
               f"(экономия {fmt_size(saved)}, {pct:.0f}%).")
        self.lbl_status.setText(msg.replace("\n", "   "))
        self.log.appendPlainText("\n" + msg)
        self.log.appendPlainText(f"Манифест: {os.path.join(m['output_dir'], MANIFEST_NAME)}")
        box = QtWidgets.QMessageBox(self)
        box.setWindowTitle(APP_NAME)
        box.setIcon(QtWidgets.QMessageBox.Information)
        box.setText(msg)
        open_btn = box.addButton("Открыть папку", QtWidgets.QMessageBox.AcceptRole)
        box.addButton("OK", QtWidgets.QMessageBox.RejectRole)
        box.exec()
        if box.clickedButton() == open_btn:
            self._open_output()

    def _on_failed(self, msg):
        self.btn_run.setEnabled(True)
        self.btn_stop.setEnabled(False)
        self.lbl_status.setText("Ошибка.")
        QtWidgets.QMessageBox.critical(self, APP_NAME, msg)

    # ---- prefs ----
    def _save_prefs(self):
        q = self.qset
        q.setValue("out", self.ed_out.text())
        q.setValue("color", self.spin_color.value())
        q.setValue("float_policy", self.rb_float_resize.isChecked())
        q.setValue("float_edge", self.spin_float.value())
        q.setValue("jpeg", self.spin_jpeg.value())
        q.setValue("pow2", self.chk_pow2.isChecked())

    def _load_prefs(self):
        q = self.qset
        if q.contains("out"):
            self.ed_out.setText(q.value("out", ""))
            self.spin_color.setValue(int(q.value("color", 2048)))
            if q.value("float_policy", False, type=bool):
                self.rb_float_resize.setChecked(True)
            self.spin_float.setValue(int(q.value("float_edge", 4096)))
            self.spin_jpeg.setValue(int(q.value("jpeg", 90)))
            self.chk_pow2.setChecked(q.value("pow2", False, type=bool))


# ----------------------------------------------------------- retro theme ---

# Washed-olive CRT / old-terminal palette inspired by classic amber/green monitors.
_C = {
    "bg":     "#9aa07a",
    "panel":  "#8e9470",
    "panel2": "#a6ac85",
    "ink":    "#1f230f",
    "dim":    "#454b2c",
    "edit":   "#b4b892",
    "border": "#3b4124",
    "border2":"#5b6238",
    "accent": "#3f6e9c",
    "proc":   "#566030",
    "proc2":  "#67723a",
    "proctx": "#edefcf",
}

_QSS = """
* { font-family: "Consolas","Cascadia Mono","Lucida Console","Courier New",monospace; font-size: 12px; }
QMainWindow, QWidget { background: %(bg)s; color: %(ink)s; }
QToolTip {
    background: #23280f; color: %(proctx)s; border: 1px solid %(border2)s;
    padding: 5px 7px; font-family: "Consolas",monospace;
}
QLabel { background: transparent; }
QLabel#title { font-size: 26px; font-weight: 800; color: #23280f; letter-spacing: 2px; }
QLabel#subtitle { color: %(dim)s; font-size: 11px; }
QLabel#hint { color: %(dim)s; }
QLabel#subhead { font-weight: 700; color: #2c3218; }
QLabel#footer { color: %(dim)s; font-size: 11px; padding-top: 2px; }
QLabel#footer a { color: %(accent)s; text-decoration: none; }

QGroupBox {
    background: %(panel)s; border: 2px solid %(border)s; border-radius: 0;
    margin-top: 16px; padding: 10px 10px 8px 10px; font-weight: 700;
}
QGroupBox::title {
    subcontrol-origin: margin; subcontrol-position: top left;
    left: 10px; padding: 2px 8px; background: %(border)s; color: %(proctx)s;
}

QLineEdit, QPlainTextEdit, QListWidget, QSpinBox, QDoubleSpinBox, QComboBox, QTableWidget {
    background: %(edit)s; color: %(ink)s; border: 2px solid %(border)s;
    border-radius: 0; selection-background-color: %(accent)s; selection-color: #fff;
}
QPlainTextEdit#log { background: #20240f; color: #b9c08c; border: 2px solid %(border)s; }
QLineEdit:focus, QSpinBox:focus, QDoubleSpinBox:focus, QComboBox:focus { border: 2px solid %(accent)s; }
QListWidget::item:alternate { background: #aab084; }
QListWidget::item:selected { background: %(accent)s; color: #fff; }

QPushButton, QToolButton {
    background: %(panel2)s; color: %(ink)s; border: 2px solid %(border)s;
    border-radius: 0; padding: 5px 10px; font-weight: 700;
}
QPushButton:hover, QToolButton:hover { background: #b2b88f; }
QPushButton:pressed, QToolButton:pressed { background: #7e8460; }
QToolButton:checked { background: %(accent)s; color: #fff; border-color: #29435f; }
QPushButton#process {
    background: %(proc)s; color: %(proctx)s; border: 2px solid #2c3116;
    font-size: 15px; font-weight: 800; letter-spacing: 2px;
}
QPushButton#process:hover { background: %(proc2)s; }
QPushButton#process:disabled { background: #7c7f63; color: #d2d4ba; }

QProgressBar {
    border: 2px solid %(border)s; border-radius: 0; background: %(edit)s;
    text-align: center; color: %(ink)s; font-weight: 700;
}
QProgressBar::chunk { background: %(proc)s; margin: 1px; width: 8px; }

QHeaderView::section {
    background: %(border)s; color: %(proctx)s; border: 1px solid %(border2)s;
    padding: 4px; font-weight: 700;
}
QTableWidget { gridline-color: %(border)s; alternate-background-color: #aab084; }

QCheckBox, QRadioButton { background: transparent; spacing: 7px; }
QCheckBox::indicator, QRadioButton::indicator {
    width: 14px; height: 14px; border: 2px solid %(border)s; background: %(edit)s;
}
QRadioButton::indicator { border-radius: 9px; }
QCheckBox::indicator:checked, QRadioButton::indicator:checked {
    background: %(accent)s; border-color: #29435f;
}
QCheckBox::indicator:hover, QRadioButton::indicator:hover { border-color: %(accent)s; }

QFrame#rule { color: %(border)s; background: %(border)s; max-height: 2px; }

QSpinBox::up-button, QSpinBox::down-button,
QDoubleSpinBox::up-button, QDoubleSpinBox::down-button {
    background: %(panel2)s; border: 1px solid %(border)s; width: 16px;
}
QScrollBar:vertical { background: %(panel)s; width: 13px; border: 1px solid %(border)s; }
QScrollBar::handle:vertical { background: %(border2)s; min-height: 22px; }
QScrollBar:horizontal { background: %(panel)s; height: 13px; border: 1px solid %(border)s; }
QScrollBar::handle:horizontal { background: %(border2)s; min-width: 22px; }
QScrollBar::add-line, QScrollBar::sub-line { width: 0; height: 0; }
""" % _C


def _apply_retro(app: QtWidgets.QApplication):
    app.setStyle("Fusion")
    c = QtGui.QColor
    pal = QtGui.QPalette()
    pal.setColor(QtGui.QPalette.Window, c(_C["bg"]))
    pal.setColor(QtGui.QPalette.WindowText, c(_C["ink"]))
    pal.setColor(QtGui.QPalette.Base, c(_C["edit"]))
    pal.setColor(QtGui.QPalette.AlternateBase, c("#aab084"))
    pal.setColor(QtGui.QPalette.Text, c(_C["ink"]))
    pal.setColor(QtGui.QPalette.Button, c(_C["panel2"]))
    pal.setColor(QtGui.QPalette.ButtonText, c(_C["ink"]))
    pal.setColor(QtGui.QPalette.ToolTipBase, c("#23280f"))
    pal.setColor(QtGui.QPalette.ToolTipText, c(_C["proctx"]))
    pal.setColor(QtGui.QPalette.Highlight, c(_C["accent"]))
    pal.setColor(QtGui.QPalette.HighlightedText, c("#ffffff"))
    pal.setColor(QtGui.QPalette.Link, c(_C["accent"]))
    app.setPalette(pal)
    f = QtGui.QFont("Consolas", 10)
    f.setStyleHint(QtGui.QFont.Monospace)
    app.setFont(f)
    app.setStyleSheet(_QSS)


def main(argv=None):
    app = QtWidgets.QApplication(argv if argv is not None else sys.argv)
    app.setApplicationName(APP_NAME)
    _apply_retro(app)
    w = MainWindow()
    w.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()

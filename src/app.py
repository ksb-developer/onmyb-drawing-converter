"""OnmyB 도면 변환기 - DWG ↔ DXF 일괄 변환, PDF 출력."""
from __future__ import annotations

import json
import os
import subprocess
import sys
import time

from PySide6.QtCore import QObject, Qt, QThread, Signal
from PySide6.QtGui import QColor, QFont, QIcon, QPalette
from PySide6.QtWidgets import (
    QAbstractItemView, QApplication, QButtonGroup, QCheckBox, QComboBox, QFileDialog, QFrame,
    QGridLayout, QHBoxLayout, QHeaderView, QLabel, QLineEdit, QMainWindow, QMessageBox,
    QProgressBar, QPushButton, QRadioButton, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget,
    QDialog, QDialogButtonBox, QFormLayout,
)

import engines as E

APP_NAME = "OnmyB 도면 변환기"
APP_VER = "1.1"

MODES = {
    # 모드: (표시 이름, 입력 확장자, 출력 확장자)
    "dwg2dxf": ("DWG → DXF", (".dwg",), "dxf"),
    "dxf2dwg": ("DXF → DWG", (".dxf",), "dwg"),
    "pdf": ("PDF로 출력", (".dwg", ".dxf"), "pdf"),
}


def app_dir() -> str:
    if getattr(sys, "frozen", False):
        return os.path.dirname(sys.executable)
    return os.path.dirname(os.path.abspath(__file__))


SETTINGS_PATH = os.path.join(app_dir(), "설정.json")
DEFAULTS = {
    "mode": "dwg2dxf",
    "version": E.DEFAULT_VERSION,
    "paper": E.DEFAULT_PAPER,
    "color": False,
    "recursive": True,
    "out_mode": "beside",  # beside | folder
    "out_dir": "",
    "engine": "auto",      # auto | autocad | oda
    "acad_path": "",
    "oda_path": "",
}


def load_settings() -> dict:
    s = dict(DEFAULTS)
    try:
        with open(SETTINGS_PATH, encoding="utf-8") as f:
            s.update(json.load(f))
    except Exception:
        pass
    return s


def save_settings(s: dict):
    try:
        with open(SETTINGS_PATH, "w", encoding="utf-8") as f:
            json.dump(s, f, ensure_ascii=False, indent=2)
    except Exception:
        pass


# ------------------------------------------------------------------ 작업 스레드
class Worker(QObject):
    row_status = Signal(int, str, str, str)  # row, 상태, 내용, 색
    progress = Signal(int)
    finished = Signal(int, int, float)

    def __init__(self, items, settings):
        super().__init__()
        self.items = items  # [(row, src, base_dir)]
        self.s = settings
        self._stop = False
        self._engine = None

    def stop(self):
        self._stop = True
        if self._engine:
            self._engine.cancel()

    def _pick_engine(self, target):
        acad = self.s.get("acad_path") or E.find_accoreconsole()
        oda = self.s.get("oda_path") or E.find_oda()
        acad = acad if acad and os.path.exists(acad) else None
        oda = oda if oda and os.path.exists(oda) else None
        pref = self.s.get("engine", "auto")
        if pref == "oda" and oda and target != "pdf":
            return E.ODAEngine(oda)
        if pref == "autocad" and acad:
            return E.AutoCADEngine(acad)
        if acad:
            return E.AutoCADEngine(acad)
        if oda:
            return E.ODAEngine(oda)
        return None

    def _dest(self, src, base, ext):
        stem = E.safe_stem(src)
        if self.s["out_mode"] == "folder" and self.s.get("out_dir"):
            rel = os.path.relpath(os.path.dirname(src), base) if base else "."
            folder = os.path.normpath(os.path.join(self.s["out_dir"], rel))
        else:
            folder = os.path.dirname(src)
        return os.path.join(folder, stem + "." + ext)

    def run(self):
        ok = fail = 0
        t0 = time.time()
        target = MODES[self.s["mode"]][2]
        for i, (row, src, base) in enumerate(self.items):
            if self._stop:
                self.row_status.emit(row, "취소", "사용자가 중지함", "#888888")
                continue
            self.row_status.emit(row, "변환 중…", "", "#1f6feb")
            t = time.time()
            try:
                job = E.Job(src, target, self._dest(src, base, target), self.s["version"],
                            self.s["paper"], self.s["color"])
                eng = self._pick_engine(target)
                self._engine = eng
                if eng is None:
                    if target == "pdf" and src.lower().endswith(".dxf"):
                        out = E.ezdxf_pdf(src, job.dest, job.paper, job.color)
                    else:
                        raise E.ConvertError("변환 엔진이 없습니다 (설정에서 AutoCAD 또는 ODA 경로 지정)")
                elif target == "pdf" and isinstance(eng, E.ODAEngine):
                    raise E.ConvertError("PDF는 AutoCAD가 있어야 합니다")
                else:
                    out = eng.convert(job)
                if self._stop:
                    raise E.ConvertError("사용자가 중지함")
                ok += 1
                self.row_status.emit(row, f"성공 ({time.time() - t:.0f}초)", out, "#1a7f37")
            except E.ConvertError as e:
                fail += 1
                self.row_status.emit(row, "실패", str(e), "#cf222e")
            except Exception as e:  # noqa: BLE001
                fail += 1
                self.row_status.emit(row, "실패", f"{type(e).__name__}: {e}", "#cf222e")
            self.progress.emit(i + 1)
        self.finished.emit(ok, fail, time.time() - t0)


# ------------------------------------------------------------------ 끌어다 놓기 영역
class DropArea(QFrame):
    dropped = Signal(list)

    def __init__(self):
        super().__init__()
        self.setAcceptDrops(True)
        self.setObjectName("drop")
        self.setMinimumHeight(70)
        lay = QVBoxLayout(self)
        self.label = QLabel("여기에 도면 파일이나 폴더를 끌어다 놓으세요")
        self.label.setAlignment(Qt.AlignCenter)
        self.label.setObjectName("dropLabel")
        lay.addWidget(self.label)

    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls():
            e.acceptProposedAction()
            self.setProperty("hover", True)
            self.style().polish(self)

    def dragLeaveEvent(self, e):
        self.setProperty("hover", False)
        self.style().polish(self)

    def dropEvent(self, e):
        self.setProperty("hover", False)
        self.style().polish(self)
        paths = [u.toLocalFile() for u in e.mimeData().urls() if u.toLocalFile()]
        self.dropped.emit(paths)


# ------------------------------------------------------------------ 설정 창
class SettingsDialog(QDialog):
    def __init__(self, parent, s):
        super().__init__(parent)
        self.setWindowTitle("엔진 설정")
        self.s = s
        f = QFormLayout(self)
        self.engine = QComboBox()
        self.engine.addItem("자동 (AutoCAD 우선, 없으면 ODA)", "auto")
        self.engine.addItem("AutoCAD", "autocad")
        self.engine.addItem("ODA File Converter", "oda")
        self.engine.setCurrentIndex(max(0, self.engine.findData(s.get("engine", "auto"))))
        f.addRow("사용할 엔진", self.engine)
        self.acad = self._path_row(f, "AutoCAD accoreconsole.exe", s.get("acad_path") or (E.find_accoreconsole() or ""))
        self.oda = self._path_row(f, "ODAFileConverter.exe", s.get("oda_path") or (E.find_oda() or ""))
        note = QLabel("비워 두면 자동으로 찾습니다. ODA File Converter는 무료이며 opendesign.com에서 받을 수 있습니다.")
        note.setWordWrap(True)
        note.setStyleSheet("color:#666")
        f.addRow(note)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.button(QDialogButtonBox.Ok).setText("저장")
        bb.button(QDialogButtonBox.Cancel).setText("취소")
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        f.addRow(bb)
        self.resize(620, 0)

    def _path_row(self, form, label, value):
        w = QWidget()
        h = QHBoxLayout(w)
        h.setContentsMargins(0, 0, 0, 0)
        ed = QLineEdit(value)
        b = QPushButton("찾기")
        b.clicked.connect(lambda: self._browse(ed))
        h.addWidget(ed)
        h.addWidget(b)
        form.addRow(label, w)
        return ed

    def _browse(self, ed):
        p, _ = QFileDialog.getOpenFileName(self, "실행 파일 선택", ed.text(), "실행 파일 (*.exe)")
        if p:
            ed.setText(os.path.normpath(p))

    def values(self):
        return {"engine": self.engine.currentData(), "acad_path": self.acad.text().strip(),
                "oda_path": self.oda.text().strip()}


# ------------------------------------------------------------------ 메인 창
STYLE = """
QWidget { font-family: 'Malgun Gothic'; font-size: 10pt; }
QPushButton#mode { font-size: 13pt; font-weight: bold; padding: 12px 10px; border: 2px solid #c9d1d9;
    border-radius: 8px; background: #f6f8fa; color: #24292f; }
QPushButton#mode:checked { background: #1f6feb; color: white; border-color: #1f6feb; }
QPushButton#modeSmall { font-size: 11pt; padding: 12px 10px; border: 2px solid #c9d1d9; border-radius: 8px;
    background: #f6f8fa; color: #57606a; }
QPushButton#modeSmall:checked { background: #6e40c9; color: white; border-color: #6e40c9; }
QFrame#drop { border: 2px dashed #8c959f; border-radius: 10px; background: #fafbfc; }
QFrame#drop[hover="true"] { border-color: #1f6feb; background: #eaf2ff; }
QLabel#dropLabel { color: #57606a; font-size: 11pt; }
QPushButton#start { font-size: 13pt; font-weight: bold; padding: 10px 30px; background: #1a7f37; color: white;
    border-radius: 8px; }
QPushButton#start:disabled { background: #8c959f; }
QPushButton#stop { font-size: 11pt; padding: 10px 18px; border-radius: 8px; }
QLabel#engine { color: #57606a; }
"""


class Main(QMainWindow):
    def __init__(self):
        super().__init__()
        self.s = load_settings()
        self.setWindowTitle(f"{APP_NAME}  v{APP_VER}")
        self.resize(1000, 680)
        self.thread = None
        self.worker = None
        self.entries = []  # [(src, base)]

        root = QWidget()
        v = QVBoxLayout(root)
        v.setSpacing(10)

        # 1) 변환 종류
        mode_row = QHBoxLayout()
        self.mode_group = QButtonGroup(self)
        self.mode_btns = {}
        for key in ("dwg2dxf", "dxf2dwg", "pdf"):
            b = QPushButton(MODES[key][0])
            b.setCheckable(True)
            b.setObjectName("modeSmall" if key == "pdf" else "mode")
            b.setCursor(Qt.PointingHandCursor)
            self.mode_group.addButton(b)
            self.mode_btns[key] = b
            mode_row.addWidget(b, 1 if key == "pdf" else 2)
            b.clicked.connect(lambda _=False, k=key: self.set_mode(k))
        v.addLayout(mode_row)

        # 2) 끌어다 놓기 + 파일 버튼
        self.drop = DropArea()
        self.drop.dropped.connect(self.add_paths)
        v.addWidget(self.drop)
        btn_row = QHBoxLayout()
        for text, fn in (("파일 추가", self.pick_files), ("폴더 추가", self.pick_folder),
                         ("선택 삭제", self.remove_selected), ("목록 비우기", self.clear_list)):
            b = QPushButton(text)
            b.clicked.connect(fn)
            btn_row.addWidget(b)
        self.recursive = QCheckBox("하위 폴더 포함")
        self.recursive.setChecked(self.s["recursive"])
        btn_row.addWidget(self.recursive)
        btn_row.addStretch()
        self.count_label = QLabel("0개")
        btn_row.addWidget(self.count_label)
        v.addLayout(btn_row)

        # 3) 옵션
        opt = QGridLayout()
        opt.addWidget(QLabel("저장 버전"), 0, 0)
        self.version = QComboBox()
        self.version.addItems(list(E.VERSIONS.keys()))
        self.version.setCurrentText(self.s["version"])
        opt.addWidget(self.version, 0, 1)
        self.pdf_label = QLabel("PDF 용지")
        opt.addWidget(self.pdf_label, 0, 2)
        self.paper = QComboBox()
        self.paper.addItems(list(E.PAPERS.keys()))
        self.paper.setCurrentText(self.s["paper"])
        self.paper.setToolTip("도면 전체를 용지에 맞춰 출력합니다. 가로/세로는 도면 모양에 따라 자동으로 정합니다.")
        opt.addWidget(self.paper, 0, 3)
        self.color = QComboBox()
        self.color.addItems(["흑백", "컬러"])
        self.color.setCurrentIndex(1 if self.s["color"] else 0)
        opt.addWidget(self.color, 0, 4)

        opt.addWidget(QLabel("저장 위치"), 1, 0)
        self.out_beside = QRadioButton("원본 파일 옆")
        self.out_folder = QRadioButton("지정 폴더")
        (self.out_folder if self.s["out_mode"] == "folder" else self.out_beside).setChecked(True)
        opt.addWidget(self.out_beside, 1, 1)
        opt.addWidget(self.out_folder, 1, 2)
        self.out_dir = QLineEdit(self.s["out_dir"])
        self.out_dir.setPlaceholderText("출력 폴더")
        opt.addWidget(self.out_dir, 1, 3, 1, 2)
        b = QPushButton("찾기")
        b.clicked.connect(self.pick_out_dir)
        opt.addWidget(b, 1, 5)
        opt.setColumnStretch(3, 1)
        v.addLayout(opt)
        hint = QLabel("같은 이름의 파일이 이미 있으면 덮어쓰지 않고 '이름 (1)'처럼 번호를 붙여 저장합니다.")
        hint.setStyleSheet("color:#6e7781; font-size:9pt")
        v.addWidget(hint)

        # 4) 목록
        self.table = QTableWidget(0, 3)
        self.table.setHorizontalHeaderLabels(["원본 파일", "상태", "결과 / 실패 사유"])
        hh = self.table.horizontalHeader()
        hh.setSectionResizeMode(0, QHeaderView.Stretch)
        hh.setSectionResizeMode(1, QHeaderView.Fixed)
        self.table.setColumnWidth(1, 110)
        self.table.setTextElideMode(Qt.ElideMiddle)
        hh.setSectionResizeMode(2, QHeaderView.Stretch)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.verticalHeader().setVisible(False)
        self.table.setAlternatingRowColors(True)
        self.table.cellDoubleClicked.connect(self.open_result)
        self.table.setToolTip("두 번 클릭하면 결과 파일이 있는 폴더를 엽니다")
        v.addWidget(self.table, 1)

        # 5) 하단
        bottom = QHBoxLayout()
        self.engine_label = QLabel()
        self.engine_label.setObjectName("engine")
        bottom.addWidget(self.engine_label)
        sb = QPushButton("엔진 설정")
        sb.clicked.connect(self.open_settings)
        bottom.addWidget(sb)
        credit = QLabel("made by OnmyB")
        credit.setStyleSheet("color:#8c959f; font-style:italic; margin-left:12px")
        bottom.addWidget(credit)
        bottom.addStretch()
        self.bar = QProgressBar()
        self.bar.setFixedWidth(220)
        self.bar.setFormat("%v / %m")
        bottom.addWidget(self.bar)
        self.stop_btn = QPushButton("중지")
        self.stop_btn.setObjectName("stop")
        self.stop_btn.setEnabled(False)
        self.stop_btn.clicked.connect(self.stop)
        bottom.addWidget(self.stop_btn)
        self.start_btn = QPushButton("변환 시작")
        self.start_btn.setObjectName("start")
        self.start_btn.clicked.connect(self.start)
        bottom.addWidget(self.start_btn)
        v.addLayout(bottom)

        self.setCentralWidget(root)
        self.setStyleSheet(STYLE)
        self.set_mode(self.s["mode"] if self.s["mode"] in MODES else "dwg2dxf")
        self.update_engine_label()

    # ---- 모드
    def set_mode(self, key):
        self.mode = key
        self.mode_btns[key].setChecked(True)
        is_pdf = key == "pdf"
        for w in (self.paper, self.color, self.pdf_label):
            w.setVisible(is_pdf)
        self.version.setEnabled(not is_pdf)
        exts = " / ".join(e.upper().lstrip(".") for e in MODES[key][1])
        self.drop.label.setText(f"여기에 {exts} 파일이나 폴더를 끌어다 놓으세요")
        # 모드에 맞지 않는 파일은 목록에서 빼 둔다
        keep = [(s, b) for s, b in self.entries if os.path.splitext(s)[1].lower() in MODES[key][1]]
        if len(keep) != len(self.entries):
            self.entries = keep
            self.refresh_table()

    def update_engine_label(self):
        acad = self.s.get("acad_path") or E.find_accoreconsole()
        oda = self.s.get("oda_path") or E.find_oda()
        parts = []
        if acad and os.path.exists(acad):
            parts.append("AutoCAD " + os.path.basename(os.path.dirname(acad)).replace("AutoCAD ", ""))
        if oda and os.path.exists(oda):
            parts.append("ODA")
        self.engine_label.setText("엔진: " + (", ".join(parts) if parts else "없음 (엔진 설정 필요)"))

    # ---- 목록
    def add_paths(self, paths):
        exts = MODES[self.mode][1]
        known = {s for s, _ in self.entries}
        added = 0
        for p in paths:
            p = os.path.normpath(p)
            if os.path.isdir(p):
                if self.recursive.isChecked():
                    walker = ((d, fs) for d, _, fs in os.walk(p))
                else:
                    walker = [(p, os.listdir(p))]
                for d, fs in walker:
                    for f in sorted(fs):
                        fp = os.path.join(d, f)
                        if os.path.isfile(fp) and os.path.splitext(f)[1].lower() in exts and fp not in known:
                            self.entries.append((fp, p))
                            known.add(fp)
                            added += 1
            elif os.path.isfile(p) and os.path.splitext(p)[1].lower() in exts and p not in known:
                self.entries.append((p, os.path.dirname(p)))
                known.add(p)
                added += 1
        self.refresh_table()
        if paths and not added:
            QMessageBox.information(self, APP_NAME, f"추가할 {'/'.join(e.upper() for e in exts)} 파일이 없습니다.\n"
                                                    "위쪽에서 변환 종류를 확인해 주세요.")

    def refresh_table(self):
        self.table.setRowCount(len(self.entries))
        for r, (src, base) in enumerate(self.entries):
            rel = os.path.relpath(src, os.path.dirname(base)) if base else os.path.basename(src)
            it = QTableWidgetItem(rel)
            it.setToolTip(src)
            self.table.setItem(r, 0, it)
            self.table.setItem(r, 1, QTableWidgetItem("대기"))
            self.table.setItem(r, 2, QTableWidgetItem(""))
        self.count_label.setText(f"{len(self.entries)}개")

    def pick_files(self):
        exts = " ".join("*" + e for e in MODES[self.mode][1])
        files, _ = QFileDialog.getOpenFileNames(self, "도면 파일 선택", "", f"도면 ({exts})")
        self.add_paths(files)

    def pick_folder(self):
        d = QFileDialog.getExistingDirectory(self, "폴더 선택")
        if d:
            self.add_paths([d])

    def pick_out_dir(self):
        d = QFileDialog.getExistingDirectory(self, "출력 폴더 선택", self.out_dir.text())
        if d:
            self.out_dir.setText(os.path.normpath(d))
            self.out_folder.setChecked(True)

    def remove_selected(self):
        rows = sorted({i.row() for i in self.table.selectedIndexes()}, reverse=True)
        for r in rows:
            del self.entries[r]
        self.refresh_table()

    def clear_list(self):
        self.entries = []
        self.refresh_table()

    def open_result(self, row, _col):
        item = self.table.item(row, 2)
        path = (item.data(Qt.UserRole) or "") if item else ""
        if path and os.path.exists(path):
            subprocess.Popen(["explorer", "/select,", path])
        else:
            src = self.entries[row][0]
            subprocess.Popen(["explorer", "/select,", src])

    # ---- 설정
    def collect(self):
        self.s.update({
            "mode": self.mode,
            "version": self.version.currentText(),
            "paper": self.paper.currentText(),
            "color": self.color.currentIndex() == 1,
            "recursive": self.recursive.isChecked(),
            "out_mode": "folder" if self.out_folder.isChecked() else "beside",
            "out_dir": self.out_dir.text().strip(),
        })
        save_settings(self.s)

    def open_settings(self):
        dlg = SettingsDialog(self, self.s)
        if dlg.exec():
            self.s.update(dlg.values())
            save_settings(self.s)
            self.update_engine_label()

    # ---- 실행
    def start(self):
        if not self.entries:
            QMessageBox.information(self, APP_NAME, "변환할 도면을 먼저 추가해 주세요.")
            return
        self.collect()
        if self.s["out_mode"] == "folder" and not self.s["out_dir"]:
            QMessageBox.warning(self, APP_NAME, "출력 폴더를 지정해 주세요.")
            return
        self.refresh_table()
        items = [(r, s, b) for r, (s, b) in enumerate(self.entries)]
        self.bar.setMaximum(len(items))
        self.bar.setValue(0)
        self.start_btn.setEnabled(False)
        self.stop_btn.setEnabled(True)
        self.thread = QThread()
        self.worker = Worker(items, dict(self.s))
        self.worker.moveToThread(self.thread)
        self.thread.started.connect(self.worker.run)
        self.worker.row_status.connect(self.on_row)
        self.worker.progress.connect(self.bar.setValue)
        self.worker.finished.connect(self.on_done)
        self.worker.finished.connect(self.thread.quit)
        self.thread.finished.connect(self._cleanup_thread)
        self.thread.start()

    def _cleanup_thread(self):
        if self.thread:
            self.thread.wait()
            self.worker.deleteLater()
            self.thread.deleteLater()
        self.thread = None
        self.worker = None

    def stop(self):
        if self.worker:
            self.worker.stop()
            self.stop_btn.setEnabled(False)

    def on_row(self, row, status, detail, color):
        st = QTableWidgetItem(status)
        st.setForeground(QColor(color))
        f = QFont()
        f.setBold(True)
        st.setFont(f)
        self.table.setItem(row, 1, st)
        shown = os.path.basename(detail) if detail and os.path.isabs(detail) else detail
        d = QTableWidgetItem(shown)
        d.setData(Qt.UserRole, detail)
        d.setToolTip(detail)
        self.table.setItem(row, 2, d)
        self.table.scrollToItem(st)

    def on_done(self, ok, fail, secs):
        self.start_btn.setEnabled(True)
        self.stop_btn.setEnabled(False)
        msg = f"변환 완료: 성공 {ok}건, 실패 {fail}건 ({secs:.0f}초)"
        self.statusBar().showMessage(msg)
        if fail:
            QMessageBox.warning(self, APP_NAME, msg + "\n실패 사유는 목록의 오른쪽 칸에 있습니다.")

    def closeEvent(self, e):
        self.collect()
        if self.worker:
            self.worker.stop()
        if self.thread and self.thread.isRunning():
            self.thread.quit()
            self.thread.wait(3000)
        super().closeEvent(e)


def cli(argv) -> int:
    """명령줄 모드 (다른 작업 자동화용).

    도면변환기.exe --convert dxf|dwg|pdf [--version "AutoCAD 2013"] [--out 폴더] [--paper A3] [--color]
                   [--report 결과.json] 파일또는폴더 ...
    """
    import argparse
    p = argparse.ArgumentParser(prog="도면변환기")
    p.add_argument("--convert", required=True, choices=["dxf", "dwg", "pdf"])
    p.add_argument("--version", default=E.DEFAULT_VERSION)
    p.add_argument("--out", default="")
    p.add_argument("--paper", default=E.DEFAULT_PAPER)
    p.add_argument("--color", action="store_true")
    p.add_argument("--report", default="")
    p.add_argument("paths", nargs="+")
    a = p.parse_args(argv)
    mode = {"dxf": "dwg2dxf", "dwg": "dxf2dwg", "pdf": "pdf"}[a.convert]
    exts = MODES[mode][1]
    items = []
    for path in a.paths:
        path = os.path.abspath(path)
        if os.path.isdir(path):
            for d, _, fs in os.walk(path):
                for f in sorted(fs):
                    if os.path.splitext(f)[1].lower() in exts:
                        items.append((len(items), os.path.join(d, f), path))
        elif os.path.splitext(path)[1].lower() in exts:
            items.append((len(items), path, os.path.dirname(path)))
    s = load_settings()
    s.update({"mode": mode, "version": a.version, "paper": a.paper, "color": a.color,
              "out_mode": "folder" if a.out else "beside", "out_dir": os.path.abspath(a.out) if a.out else ""})
    results = []
    w = Worker(items, s)
    w.row_status.connect(lambda r, st, d, _c: results.append({"src": items[r][1], "status": st, "detail": d})
                         if st != "변환 중…" else None)
    w.run()
    report = json.dumps(results, ensure_ascii=False, indent=2)
    if a.report:
        with open(a.report, "w", encoding="utf-8") as f:
            f.write(report)
    else:
        try:
            print(report)
        except Exception:
            pass
    return 0 if all(r["status"].startswith("성공") for r in results) else 1


def main():
    if "--convert" in sys.argv:
        sys.exit(cli(sys.argv[1:]))
    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    icon_path = os.path.join(getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__))), "icon.ico")
    if os.path.exists(icon_path):
        app.setWindowIcon(QIcon(icon_path))
    try:  # 작업 표시줄에 파이썬 대신 이 앱 아이콘이 보이도록
        import ctypes
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("OnmyB.DrawingConverter")
    except Exception:
        pass
    app.setStyle("Fusion")  # 윈도우 다크 모드와 상관없이 밝은 화면으로 고정
    pal = QPalette()
    for role, col in ((QPalette.Window, "#ffffff"), (QPalette.WindowText, "#24292f"), (QPalette.Base, "#ffffff"),
                      (QPalette.AlternateBase, "#f6f8fa"), (QPalette.Text, "#24292f"), (QPalette.Button, "#f6f8fa"),
                      (QPalette.ButtonText, "#24292f"), (QPalette.Highlight, "#1f6feb"),
                      (QPalette.HighlightedText, "#ffffff"), (QPalette.ToolTipBase, "#ffffe0"),
                      (QPalette.ToolTipText, "#24292f"), (QPalette.PlaceholderText, "#8c959f")):
        pal.setColor(role, QColor(col))
    app.setPalette(pal)
    w = Main()
    w.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()

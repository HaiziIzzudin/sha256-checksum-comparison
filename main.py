#!/usr/bin/env python3
"""SHA256 Checksum Comparator GUI using PySide6.

Adds drag-and-drop support and a progress bar while hashing.
"""

from PySide6.QtWidgets import (
    QApplication,
    QWidget,
    QPushButton,
    QLabel,
    QTextEdit,
    QVBoxLayout,
    QHBoxLayout,
    QFileDialog,
    QProgressBar,
    QTableWidget,
    QTableWidgetItem,
    QAbstractItemView,
)
from PySide6.QtGui import QColor
import hashlib
import re
import sys
from pathlib import Path


def parse_sha256_file(path):
    """Parse a checksum file and return a dict hash -> list of names (or None).

    Accepts common formats like:
      <hash>  filename
      <hash> *filename
      <hash>
    """
    entries = {}
    text = Path(path).read_text(encoding="utf-8", errors="replace")
    for line in text.splitlines():
        m = re.search(r"([A-Fa-f0-9]{64})", line)
        if m:
            h = m.group(1).lower()
            rest = line[m.end():].strip()
            if rest:
                # filename may follow; take first token and strip a leading '*'
                fname = rest.split(None, 1)[0].lstrip("*")
            else:
                fname = None
            entries.setdefault(h, []).append(fname)
    return entries


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(8192), b""):
            h.update(chunk)
    return h.hexdigest()





class MainWindow(QWidget):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("SHA256 Checksum Comparator")
        self.checksums = {}
        self.checksum_path = ""
        self.target_path = ""

        self.chk_label = QLabel("Checksum file: (none)")
        self.tgt_label = QLabel("File to check: (none)")
        self.result = QTextEdit()
        self.result.setReadOnly(True)
        self.result.setFixedHeight(140)

        btn_chk = QPushButton("Select .sha256 file")
        btn_chk.clicked.connect(self.select_checksum_file)
        btn_tgt = QPushButton("Select files to check")
        btn_tgt.clicked.connect(self.select_target_file)
        btn_clear = QPushButton("Clear")
        btn_clear.clicked.connect(self.clear_all)

        self.progress = QProgressBar()
        self.progress.setRange(0, 100)
        self.progress.setValue(0)

        # results table: File | SHA256 | Match
        self.table = QTableWidget(0, 3)
        self.table.setHorizontalHeaderLabels(["File", "SHA256", "Match"])
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)

        # enable drag-and-drop onto the window
        self.setAcceptDrops(True)

        layout = QVBoxLayout()
        row = QHBoxLayout()
        row.addWidget(btn_chk)
        row.addWidget(btn_tgt)
        row.addWidget(btn_clear)
        layout.addLayout(row)
        layout.addWidget(self.chk_label)
        layout.addWidget(self.tgt_label)
        layout.addWidget(self.result)
        layout.addWidget(self.progress)
        layout.addWidget(self.table)
        self.setLayout(layout)

        # queue for multiple files
        self.queue = []  # list of (path, row_index)
        self._running = False

    def clear_all(self):
        """Clear the result output and the table; reset queue and progress."""
        try:
            self.result.clear()
            self.table.setRowCount(0)
            self.queue.clear()
            self.progress.setValue(0)
            self.tgt_label.setText("File to check: (none)")
            self._running = False
        except Exception:
            pass

    def select_checksum_file(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "Open checksum file", "", "Checksum files (*.sha256 *.txt);;All files (*)"
        )
        if path:
            try:
                self.checksums = parse_sha256_file(path)
                self.checksum_path = path
                self.chk_label.setText(f"Checksum file: {Path(path).name}")
                self.result.append(f"Loaded {len(self.checksums)} checksum(s) from {Path(path).name}")
            except Exception as e:
                self.result.append(f"Failed to read checksum file: {e}")

    def select_target_file(self):
        paths, _ = QFileDialog.getOpenFileNames(self, "Select files to check", "", "All files (*)")
        if paths:
            self.add_target_files(paths)
            self.process_next()

    def add_target_files(self, paths):
        for p in paths:
            row = self.table.rowCount()
            self.table.insertRow(row)
            self.table.setItem(row, 0, QTableWidgetItem(Path(p).name))
            self.table.setItem(row, 1, QTableWidgetItem(""))
            self.table.setItem(row, 2, QTableWidgetItem("Pending"))
            self.queue.append((p, row))
            self.result.append(f"Queued {Path(p).name} for checking")

    def process_next(self):
        if self._running:
            return
        if not self.queue:
            return
        path, row = self.queue.pop(0)
        self._current_row = row
        self._running = True
        self.tgt_label.setText(f"File to check: {Path(path).name}")
        self.start_hashing(path)

    def start_hashing(self, path: str):
        self.result.append(f"Starting hash for {Path(path).name}...")
        self.progress.setValue(0)
        self.disable_ui(True)
        try:
            p = Path(path)
            total = p.stat().st_size if p.exists() else 0
            h = hashlib.sha256()
            read = 0
            with open(path, "rb") as f:
                for chunk in iter(lambda: f.read(64 * 1024), b""):
                    h.update(chunk)
                    read += len(chunk)
                    if total:
                        perc = int(read * 100 / total)
                        self.progress.setValue(perc)
                    QApplication.processEvents()
            self.progress.setValue(100)
            digest = h.hexdigest()
            # reuse existing finished handler
            self.on_hash_finished(digest)
        except Exception as e:
            self.on_hash_error(str(e))

    def on_hash_finished(self, digest: str):
        self.result.append(f"Computed SHA256: {digest}")
        # update table for current row
        try:
            self.table.setItem(self._current_row, 1, QTableWidgetItem(digest))
            matched = False
            if self.checksums:
                matches = self.checksums.get(digest.lower())
                if matches:
                    names = ', '.join([n if n else "(no name)" for n in matches])
                    self.table.setItem(self._current_row, 2, QTableWidgetItem(names))
                    # color the row yellow
                    for col in range(self.table.columnCount()):
                        item = self.table.item(self._current_row, col)
                        if item is not None:
                            item.setBackground(QColor("#867900"))
                    matched = True
            if not matched:
                self.table.setItem(self._current_row, 2, QTableWidgetItem("(unique)"))
        except Exception:
            pass
        self.disable_ui(False)
        self._running = False
        # process next in queue
        self.process_next()

    def on_hash_error(self, msg: str):
        self.result.append(f"Failed to compute checksum: {msg}")
        self.disable_ui(False)

    def disable_ui(self, disabled: bool):
        for w in self.findChildren(QPushButton):
            w.setDisabled(disabled)

    def dragEnterEvent(self, event):
        # accept files
        if event.mimeData().hasUrls():
            event.acceptProposedAction()

    def dropEvent(self, event):
        urls = event.mimeData().urls()
        if not urls:
            return
        # handle multiple dropped files
        dropped = [u.toLocalFile() for u in urls if u.isLocalFile()]
        checksum_paths = [p for p in dropped if p.lower().endswith((".sha256", ".txt"))]
        target_paths = [p for p in dropped if p not in checksum_paths]

        for path in checksum_paths:
            try:
                self.checksums = parse_sha256_file(path)
                self.checksum_path = path
                self.chk_label.setText(f"Checksum file: {Path(path).name}")
                self.result.append(f"Loaded {len(self.checksums)} checksum(s) from {Path(path).name} (dropped)")
            except Exception as e:
                self.result.append(f"Failed to read checksum file: {e}")

        if target_paths:
            self.add_target_files(target_paths)
            self.process_next()

    def check_match(self, digest: str):
        if not self.checksums:
            self.result.append("No checksums loaded to compare against.")
            return
        matches = self.checksums.get(digest.lower())
        if matches:
            names = ', '.join([n if n else "(no name)" for n in matches])
            self.result.append(f"MATCH: checksum matches entry for {names}")
        else:
            self.result.append("No matching checksum found.")

    # no closeEvent thread handling needed (hashing runs in main thread)


def main():
    app = QApplication(sys.argv)
    win = MainWindow()
    win.resize(700, 600)
    win.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()

import sys

from PySide6.QtWidgets import QApplication

from video_editor.main_window import MainWindow


APP_STYLESHEET = """
QMainWindow, QWidget { background: #101218; color: #e7e9ef; }
QMenuBar, QMenu, QToolBar { background: #171a22; color: #e7e9ef; }
QMenuBar::item:selected, QMenu::item:selected { background: #292e3b; }
QPushButton { background: #242936; border: 1px solid #343a49; border-radius: 6px; padding: 7px 12px; }
QPushButton:hover { background: #303748; }
QPushButton:pressed { background: #3b4560; }
QListWidget, QTreeWidget, QTableWidget { background: #171a22; border: 1px solid #292e39; border-radius: 6px; }
QHeaderView::section { background: #202430; padding: 6px; border: 0; }
QStatusBar { background: #171a22; color: #9da5b5; }
QSplitter::handle { background: #292e39; }
QScrollArea { border: 0; }
"""


def main() -> int:
    app = QApplication(sys.argv)
    app.setApplicationName("Video Editor")
    app.setStyle("Fusion")
    app.setStyleSheet(APP_STYLESHEET)

    window = MainWindow()
    window.show()
    return app.exec()

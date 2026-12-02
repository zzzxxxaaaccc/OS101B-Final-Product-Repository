"""Level 2 - Multi-Widget Settings Panel (PyQt6)."""
import sys
from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (QApplication, QMainWindow, QWidget, QVBoxLayout, QFormLayout,
                             QGroupBox, QLineEdit, QCheckBox, QComboBox, QSlider,
                             QPushButton, QLabel)


class SettingsWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Level 2 - Settings")
        self.resize(420, 360)
        central = QWidget()
        self.setCentralWidget(central)
        root = QVBoxLayout(central)

        profile = QGroupBox("Profile")
        form = QFormLayout(profile)
        self.name = QLineEdit()
        self.email = QLineEdit()
        form.addRow("Display name", self.name)
        form.addRow("Email", self.email)
        root.addWidget(profile)

        prefs = QGroupBox("Preferences")
        pl = QVBoxLayout(prefs)
        pl.addWidget(QCheckBox("Dark mode"))
        self.lang = QComboBox()
        self.lang.addItems(["English", "Filipino", "Español"])
        pl.addWidget(self.lang)
        slider = QSlider(Qt.Orientation.Horizontal)
        slider.setRange(8, 24)
        pl.addWidget(slider)
        root.addWidget(prefs)

        self.result = QLabel("")
        save = QPushButton("Save")
        save.clicked.connect(lambda: self.result.setText(f"Saved settings for {self.name.text() or 'anonymous'}"))
        root.addWidget(save)
        root.addWidget(self.result)


if __name__ == "__main__":
    app = QApplication(sys.argv)
    win = SettingsWindow()
    win.show()
    sys.exit(app.exec())

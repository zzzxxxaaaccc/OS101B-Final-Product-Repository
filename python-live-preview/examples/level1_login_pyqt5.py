"""Level 1 - Simple Login Form (PyQt5)."""
import sys
from PyQt5.QtWidgets import (QApplication, QWidget, QVBoxLayout, QLabel,
                             QLineEdit, QPushButton)

app = QApplication(sys.argv)

window = QWidget()
window.setWindowTitle("Level 1 - Login (PyQt5)")
window.resize(340, 260)
layout = QVBoxLayout(window)
layout.addWidget(QLabel("Username"))
username = QLineEdit()
layout.addWidget(username)
layout.addWidget(QLabel("Password"))
password = QLineEdit()
password.setEchoMode(QLineEdit.Password)
layout.addWidget(password)
status = QLabel("")
button = QPushButton("Log in")
button.clicked.connect(lambda: status.setText(f"Welcome, {username.text()}!"))
layout.addWidget(button)
layout.addWidget(status)

window.show()
sys.exit(app.exec_())

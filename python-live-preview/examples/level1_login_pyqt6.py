"""Level 1 - Simple Login Form (PyQt6)."""
import sys
from PyQt6.QtWidgets import (QApplication, QWidget, QVBoxLayout, QLabel,
                             QLineEdit, QPushButton)

app = QApplication(sys.argv)

window = QWidget()
window.setWindowTitle("Level 1 - Login")
window.resize(340, 260)
layout = QVBoxLayout(window)

title = QLabel("Sign in")
title.setStyleSheet("font-size: 18px; font-weight: bold;")
layout.addWidget(title)

layout.addWidget(QLabel("Username"))
username = QLineEdit()
layout.addWidget(username)

layout.addWidget(QLabel("Password"))
password = QLineEdit()
password.setEchoMode(QLineEdit.EchoMode.Password)
layout.addWidget(password)

status = QLabel("")


def login():
    if username.text() and password.text():
        status.setText(f"Welcome, {username.text()}!")
    else:
        status.setText("Please fill in both fields")


button = QPushButton("Log in")
button.clicked.connect(login)
layout.addWidget(button)
layout.addWidget(status)

window.show()
sys.exit(app.exec())

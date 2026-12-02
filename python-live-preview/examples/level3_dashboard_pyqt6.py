"""Level 3 - Data-Entry Dashboard (PyQt6)."""
import sys
from PyQt6.QtWidgets import (QApplication, QMainWindow, QWidget, QVBoxLayout, QHBoxLayout,
                             QLineEdit, QPushButton, QTableWidget, QTableWidgetItem, QLabel)


class Dashboard(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Level 3 - Inventory Dashboard")
        self.resize(640, 420)
        self.grand = 0.0
        central = QWidget()
        self.setCentralWidget(central)
        layout = QVBoxLayout(central)

        bar = QHBoxLayout()
        self.item = QLineEdit()
        self.item.setPlaceholderText("Item")
        self.qty = QLineEdit()
        self.qty.setPlaceholderText("Quantity")
        self.price = QLineEdit()
        self.price.setPlaceholderText("Price")
        add = QPushButton("Add")
        add.clicked.connect(self.add_row)
        for w in (self.item, self.qty, self.price, add):
            bar.addWidget(w)
        layout.addLayout(bar)

        self.table = QTableWidget(0, 4)
        self.table.setHorizontalHeaderLabels(["Item", "Qty", "Price", "Total"])
        layout.addWidget(self.table)
        self.summary = QLabel("Total: 0.00")
        layout.addWidget(self.summary)

    def add_row(self):
        try:
            qty, price = int(self.qty.text()), float(self.price.text())
        except ValueError:
            self.summary.setText("Quantity must be an integer and Price a number")
            return
        total = qty * price
        self.grand += total
        row = self.table.rowCount()
        self.table.insertRow(row)
        for col, val in enumerate([self.item.text(), qty, f"{price:.2f}", f"{total:.2f}"]):
            self.table.setItem(row, col, QTableWidgetItem(str(val)))
        self.summary.setText(f"Total: {self.grand:.2f}")


app = QApplication(sys.argv)
win = Dashboard()
win.show()
sys.exit(app.exec())

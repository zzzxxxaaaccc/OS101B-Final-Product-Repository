"""Level 3 - Data-Entry Dashboard (Tkinter)."""
import tkinter as tk
from tkinter import ttk

root = tk.Tk()
root.title("Level 3 - Inventory Dashboard")
root.geometry("640x420")

entry_bar = ttk.Frame(root, padding=10)
entry_bar.pack(fill="x")
fields = {}
for col, label in enumerate(["Item", "Quantity", "Price"]):
    ttk.Label(entry_bar, text=label).grid(row=0, column=col, sticky="w", padx=4)
    e = ttk.Entry(entry_bar, width=16)
    e.grid(row=1, column=col, padx=4)
    fields[label] = e

table = ttk.Treeview(root, columns=("item", "qty", "price", "total"), show="headings", height=10)
for cid, text in zip(("item", "qty", "price", "total"), ("Item", "Qty", "Price", "Total")):
    table.heading(cid, text=text)
    table.column(cid, width=140, anchor="center")
table.pack(fill="both", expand=True, padx=10, pady=8)

summary = ttk.Label(root, text="Total: 0.00", font=("Segoe UI", 11, "bold"))
summary.pack(anchor="e", padx=12, pady=(0, 8))
grand = [0.0]


def add_row():
    try:
        qty = int(fields["Quantity"].get())
        price = float(fields["Price"].get())
    except ValueError:
        summary.config(text="Quantity must be an integer and Price a number")
        return
    total = qty * price
    grand[0] += total
    table.insert("", "end", values=(fields["Item"].get(), qty, f"{price:.2f}", f"{total:.2f}"))
    summary.config(text=f"Total: {grand[0]:.2f}")


ttk.Button(entry_bar, text="Add", command=add_row).grid(row=1, column=3, padx=8)

root.mainloop()

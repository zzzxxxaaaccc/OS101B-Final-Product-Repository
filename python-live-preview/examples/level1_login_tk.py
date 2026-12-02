"""Level 1 - Simple Login Form (Tkinter)."""
import tkinter as tk
from tkinter import ttk

root = tk.Tk()
root.title("Level 1 - Login")
root.geometry("340x260")

frame = ttk.Frame(root, padding=20)
frame.pack(fill="both", expand=True)

ttk.Label(frame, text="Sign in", font=("Segoe UI", 16, "bold")).pack(pady=(0, 12))
ttk.Label(frame, text="Username").pack(anchor="w")
username = ttk.Entry(frame)
username.pack(fill="x", pady=(0, 8))
ttk.Label(frame, text="Password").pack(anchor="w")
password = ttk.Entry(frame, show="*")
password.pack(fill="x", pady=(0, 12))

status = ttk.Label(frame, text="")


def login():
    if username.get() and password.get():
        status.config(text=f"Welcome, {username.get()}!")
    else:
        status.config(text="Please fill in both fields")


ttk.Button(frame, text="Log in", command=login).pack(fill="x")
status.pack(pady=8)

root.mainloop()

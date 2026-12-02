"""Level 2 - Multi-Widget Settings Panel (Tkinter)."""
import tkinter as tk
from tkinter import ttk


class SettingsApp(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("Level 2 - Settings")
        self.geometry("420x360")
        self.configure(padx=16, pady=16)

        form = ttk.LabelFrame(self, text="Profile", padding=12)
        form.pack(fill="x")
        ttk.Label(form, text="Display name").grid(row=0, column=0, sticky="w")
        self.name = ttk.Entry(form, width=28)
        self.name.grid(row=0, column=1, padx=8, pady=4)
        ttk.Label(form, text="Email").grid(row=1, column=0, sticky="w")
        self.email = ttk.Entry(form, width=28)
        self.email.grid(row=1, column=1, padx=8, pady=4)

        prefs = ttk.LabelFrame(self, text="Preferences", padding=12)
        prefs.pack(fill="x", pady=12)
        self.dark = tk.BooleanVar(value=False)
        ttk.Checkbutton(prefs, text="Dark mode", variable=self.dark).pack(anchor="w")
        ttk.Label(prefs, text="Language").pack(anchor="w", pady=(8, 0))
        self.lang = ttk.Combobox(prefs, values=["English", "Filipino", "Español"], state="readonly")
        self.lang.current(0)
        self.lang.pack(fill="x")
        ttk.Label(prefs, text="Font size").pack(anchor="w", pady=(8, 0))
        ttk.Scale(prefs, from_=8, to=24, orient="horizontal").pack(fill="x")

        self.result = ttk.Label(self, text="")
        ttk.Button(self, text="Save", command=self.save).pack(anchor="e")
        self.result.pack(anchor="w")

    def save(self):
        self.result.config(text=f"Saved settings for {self.name.get() or 'anonymous'}")


if __name__ == "__main__":
    SettingsApp().mainloop()

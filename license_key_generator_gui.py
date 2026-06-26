# -*- coding: utf-8 -*-
"""Composite machine-code license generator GUI."""

from pathlib import Path
import sys
import tkinter as tk
from tkinter import messagebox

from license_key_generator import (
    format_machine_code,
    generate_license_key_for_machine_code,
    get_machine_code_record,
    normalize_machine_code,
)


APP_NAME = "video autoV3.0 复合机器码卡密生成器"
BG_COLOR = "#101722"
CARD_COLOR = "#182333"
TEXT_COLOR = "#f4f7fb"
MUTED_COLOR = "#9bb0c9"
SUCCESS_COLOR = "#4dd0a8"
ERROR_COLOR = "#ff8a80"
PRIMARY_COLOR = "#2878ff"
SECONDARY_COLOR = "#6d4c41"
ACCENT_COLOR = "#00a896"
NEUTRAL_COLOR = "#58657a"
ENTRY_BG = "#f6f8fb"
ENTRY_FG = "#102030"


def get_application_base_dir():
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent


APP_BASE_DIR = get_application_base_dir()
ICON_PATH = APP_BASE_DIR / "movie.ico"


class LicenseKeyGeneratorApp:
    """Desktop machine-code license generator."""

    def __init__(self, root):
        self.root = root
        self.root.title(APP_NAME)
        self.root.geometry("1120x540")
        self.root.minsize(1020, 500)
        self.root.configure(bg=BG_COLOR)
        self._set_icon()

        self.machine_code_var = tk.StringVar()
        self.license_var = tk.StringVar()
        self.status_var = tk.StringVar(value="等待生成卡密")

        self._build_layout()
        self._bind_shortcuts()
        self.load_local_machine_code()

    def _set_icon(self):
        if ICON_PATH.exists():
            try:
                self.root.iconbitmap(str(ICON_PATH))
            except Exception:
                pass

    def _build_layout(self):
        main = tk.Frame(self.root, bg=BG_COLOR, padx=28, pady=24)
        main.pack(fill="both", expand=True)

        hero = tk.Frame(main, bg=CARD_COLOR, padx=24, pady=20)
        hero.pack(fill="x", pady=(0, 18))

        tk.Label(
            hero,
            text="video autoV3.0",
            bg=CARD_COLOR,
            fg=TEXT_COLOR,
            anchor="w",
            font=("Microsoft YaHei UI", 30, "bold"),
        ).pack(fill="x")

        tk.Label(
            hero,
            text="复合机器码卡密生成器，适用于新的设备绑定规则。",
            bg=CARD_COLOR,
            fg=MUTED_COLOR,
            anchor="w",
            font=("Microsoft YaHei UI", 13),
        ).pack(fill="x", pady=(8, 0))

        card = tk.Frame(main, bg=CARD_COLOR, padx=28, pady=24)
        card.pack(fill="both", expand=True)
        card.grid_columnconfigure(1, weight=1)

        self._make_row(
            card,
            row=0,
            label_text="用户机器码",
            variable=self.machine_code_var,
            readonly=False,
        )
        self._make_row(
            card,
            row=1,
            label_text="生成卡密",
            variable=self.license_var,
            readonly=True,
        )

        tk.Label(
            card,
            text="支持直接输入或粘贴复合机器码，例如 81C2BE13-B5C3631A-FF40ABCA-D4CA394D",
            bg=CARD_COLOR,
            fg=MUTED_COLOR,
            anchor="w",
            font=("Microsoft YaHei UI", 11),
        ).grid(row=2, column=0, columnspan=2, sticky="ew", pady=(0, 8))

        self.status_label = tk.Label(
            card,
            textvariable=self.status_var,
            bg=CARD_COLOR,
            fg=MUTED_COLOR,
            anchor="w",
            font=("Microsoft YaHei UI", 12),
        )
        self.status_label.grid(row=3, column=0, columnspan=2, sticky="ew", pady=(0, 18))

        buttons = tk.Frame(card, bg=CARD_COLOR)
        buttons.grid(row=4, column=0, columnspan=2, sticky="w")

        self._make_button(buttons, "生成卡密", PRIMARY_COLOR, self.generate_key).pack(side="left", padx=(0, 14))
        self._make_button(buttons, "复制卡密", ACCENT_COLOR, self.copy_key).pack(side="left", padx=(0, 14))
        self._make_button(buttons, "粘贴机器码", SECONDARY_COLOR, self.paste_machine_code).pack(side="left", padx=(0, 14))
        self._make_button(buttons, "读取本机机器码", "#7e57c2", self.load_local_machine_code).pack(side="left", padx=(0, 14))
        self._make_button(buttons, "清空", NEUTRAL_COLOR, self.clear_all).pack(side="left")

    def _make_row(self, parent, row, label_text, variable, readonly):
        label = tk.Label(
            parent,
            text=label_text,
            bg=CARD_COLOR,
            fg=TEXT_COLOR,
            anchor="w",
            font=("Microsoft YaHei UI", 16, "bold"),
            width=10,
        )
        label.grid(row=row, column=0, sticky="w", pady=(0, 18), padx=(0, 18))

        entry = tk.Entry(
            parent,
            textvariable=variable,
            font=("Consolas", 18),
            bg=ENTRY_BG,
            fg=ENTRY_FG,
            relief="flat",
            bd=0,
            insertbackground=ENTRY_FG,
        )
        if readonly:
            entry.configure(state="readonly", readonlybackground=ENTRY_BG)
            self.license_entry = entry
        else:
            self.machine_code_entry = entry
        entry.grid(row=row, column=1, sticky="ew", ipady=10, pady=(0, 18))

    def _make_button(self, parent, text, bg, command):
        return tk.Button(
            parent,
            text=text,
            command=command,
            bg=bg,
            fg="#ffffff",
            activebackground=bg,
            activeforeground="#ffffff",
            relief="flat",
            bd=0,
            cursor="hand2",
            font=("Microsoft YaHei UI", 12, "bold"),
            padx=20,
            pady=10,
        )

    def _bind_shortcuts(self):
        self.root.bind("<Return>", lambda _event: self.generate_key())
        self.root.bind("<Control-v>", lambda _event: self.paste_machine_code())
        self.root.bind("<Control-V>", lambda _event: self.paste_machine_code())
        self.root.bind("<Control-c>", lambda _event: self.copy_key())
        self.root.bind("<Control-C>", lambda _event: self.copy_key())

    def set_status(self, text, color=MUTED_COLOR):
        self.status_var.set(text)
        self.status_label.configure(fg=color)

    def load_local_machine_code(self):
        record = get_machine_code_record()
        if not record:
            self.set_status("未读取到当前设备复合机器码，请手动输入。", ERROR_COLOR)
            return

        self.machine_code_var.set(record["formatted_machine_code"])
        self.machine_code_entry.icursor("end")
        self.machine_code_entry.focus_set()
        self.set_status(
            f"已自动读取当前设备机器码: {record['formatted_machine_code']}",
            SUCCESS_COLOR,
        )

    def paste_machine_code(self):
        try:
            clipboard_text = self.root.clipboard_get().strip()
        except tk.TclError:
            self.set_status("剪贴板为空，无法粘贴机器码。", ERROR_COLOR)
            return

        self.machine_code_var.set(clipboard_text)
        self.machine_code_entry.icursor("end")
        self.machine_code_entry.focus_set()
        self.set_status("已粘贴机器码，按回车或点击“生成卡密”即可生成。", SUCCESS_COLOR)

    def clear_all(self):
        self.machine_code_var.set("")
        self.license_var.set("")
        self.machine_code_entry.focus_set()
        self.set_status("等待输入机器码")

    def generate_key(self):
        raw_machine_code = self.machine_code_var.get().strip()
        normalized_machine_code = normalize_machine_code(raw_machine_code)
        if not normalized_machine_code:
            self.license_var.set("")
            self.set_status("机器码格式无效，请输入正确的复合机器码。", ERROR_COLOR)
            messagebox.showerror("生成失败", "机器码格式无效，请输入正确的复合机器码。")
            return

        formatted_machine_code = format_machine_code(normalized_machine_code)
        self.machine_code_var.set(formatted_machine_code)

        try:
            license_key = generate_license_key_for_machine_code(normalized_machine_code)
        except Exception as exc:
            self.license_var.set("")
            self.set_status(f"生成卡密失败: {exc}", ERROR_COLOR)
            messagebox.showerror("生成失败", str(exc))
            return

        self.license_var.set(license_key)
        self.set_status("已成功生成对应卡密，可直接复制。", SUCCESS_COLOR)

    def copy_key(self):
        license_key = self.license_var.get().strip()
        if not license_key:
            self.set_status("当前没有可复制的卡密。", ERROR_COLOR)
            return

        self.root.clipboard_clear()
        self.root.clipboard_append(license_key)
        self.root.update_idletasks()
        self.set_status("卡密已复制到剪贴板。", SUCCESS_COLOR)


def main():
    root = tk.Tk()
    app = LicenseKeyGeneratorApp(root)
    root.mainloop()
    return app


if __name__ == "__main__":
    sys.exit(0 if main() is not None else 1)

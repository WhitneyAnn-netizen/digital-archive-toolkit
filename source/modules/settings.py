import json
from pathlib import Path
from tkinter import filedialog

import customtkinter as ctk


PROJECT_ROOT = Path(__file__).resolve().parents[2]
SETTINGS_FILE = PROJECT_ROOT / "config.json"

DEFAULT_SETTINGS = {
    "output_folder": str(PROJECT_ROOT / "output"),
    "default_import_mode": "Preserve original folders",
    "duplicate_handling": "Rename duplicates",
    "ignored_folders": [
        ".thumbnails",
        "cache",
        "$RECYCLE.BIN",
        "System Volume Information",
    ],
}

IMPORT_MODES = [
    "Preserve original folders",
    "Organize by date",
    "Flatten into one folder",
]

DUPLICATE_OPTIONS = [
    "Rename duplicates",
    "Skip identical files",
]


def load_settings():
    settings = DEFAULT_SETTINGS.copy()

    if SETTINGS_FILE.exists():
        try:
            with open(SETTINGS_FILE, "r", encoding="utf-8") as file_handle:
                saved_settings = json.load(file_handle)

            if isinstance(saved_settings, dict):
                settings.update(saved_settings)
        except (OSError, json.JSONDecodeError):
            pass

    return settings


def save_settings(settings):
    SETTINGS_FILE.parent.mkdir(parents=True, exist_ok=True)

    with open(SETTINGS_FILE, "w", encoding="utf-8") as file_handle:
        json.dump(settings, file_handle, indent=4)


def get_setting(name, default=None):
    return load_settings().get(name, default)


def set_setting(name, value):
    settings = load_settings()
    settings[name] = value
    save_settings(settings)


def show_settings_screen(parent):
    for widget in parent.winfo_children():
        widget.destroy()

    settings = load_settings()

    title = ctk.CTkLabel(
        parent,
        text="Settings",
        font=("Segoe UI", 28, "bold"),
    )
    title.pack(pady=(25, 10))

    instructions = ctk.CTkLabel(
        parent,
        text="Choose the default preferences used across the Digital Archive Toolkit.",
        font=("Segoe UI", 16),
        justify="center",
        wraplength=760,
    )
    instructions.pack(pady=(0, 18))

    form = ctk.CTkFrame(parent)
    form.pack(fill="x", padx=40, pady=10)

    output_label = ctk.CTkLabel(
        form,
        text="Default output folder",
        font=("Segoe UI", 15, "bold"),
        anchor="w",
    )
    output_label.grid(row=0, column=0, columnspan=2, sticky="w", padx=20, pady=(20, 6))

    output_entry = ctk.CTkEntry(
        form,
        width=560,
    )
    output_entry.grid(row=1, column=0, sticky="ew", padx=(20, 8), pady=(0, 16))
    output_entry.insert(0, settings.get("output_folder", DEFAULT_SETTINGS["output_folder"]))

    def choose_output_folder():
        current_path = output_entry.get().strip() or str(PROJECT_ROOT)

        folder_path = filedialog.askdirectory(
            initialdir=current_path,
            title="Choose Default Output Folder",
        )

        if not folder_path:
            return

        output_entry.delete(0, "end")
        output_entry.insert(0, folder_path)

    browse_button = ctk.CTkButton(
        form,
        text="Browse",
        command=choose_output_folder,
        width=100,
        height=34,
    )
    browse_button.grid(row=1, column=1, sticky="e", padx=(0, 20), pady=(0, 16))

    import_mode_label = ctk.CTkLabel(
        form,
        text="Default import organization",
        font=("Segoe UI", 15, "bold"),
        anchor="w",
    )
    import_mode_label.grid(row=2, column=0, columnspan=2, sticky="w", padx=20, pady=(4, 6))

    import_mode_menu = ctk.CTkOptionMenu(
        form,
        values=IMPORT_MODES,
        width=260,
    )
    import_mode_menu.set(
        settings.get("default_import_mode", DEFAULT_SETTINGS["default_import_mode"])
    )
    import_mode_menu.grid(row=3, column=0, columnspan=2, sticky="w", padx=20, pady=(0, 16))

    duplicate_label = ctk.CTkLabel(
        form,
        text="Default duplicate handling",
        font=("Segoe UI", 15, "bold"),
        anchor="w",
    )
    duplicate_label.grid(row=4, column=0, columnspan=2, sticky="w", padx=20, pady=(4, 6))

    duplicate_menu = ctk.CTkOptionMenu(
        form,
        values=DUPLICATE_OPTIONS,
        width=260,
    )
    duplicate_menu.set(
        settings.get("duplicate_handling", DEFAULT_SETTINGS["duplicate_handling"])
    )
    duplicate_menu.grid(row=5, column=0, columnspan=2, sticky="w", padx=20, pady=(0, 16))

    ignored_label = ctk.CTkLabel(
        form,
        text="Ignored folders",
        font=("Segoe UI", 15, "bold"),
        anchor="w",
    )
    ignored_label.grid(row=6, column=0, columnspan=2, sticky="w", padx=20, pady=(4, 6))

    ignored_text = ctk.CTkTextbox(
        form,
        height=120,
        width=660,
    )
    ignored_text.grid(row=7, column=0, columnspan=2, sticky="ew", padx=20, pady=(0, 16))
    ignored_text.insert(
        "1.0",
        "\n".join(settings.get("ignored_folders", DEFAULT_SETTINGS["ignored_folders"])),
    )

    form.grid_columnconfigure(0, weight=1)

    status = ctk.CTkLabel(
        parent,
        text="",
        font=("Segoe UI", 14),
        wraplength=720,
    )
    status.pack(pady=(10, 4))

    def save_current_settings():
        output_folder = output_entry.get().strip()
        ignored_folders = [
            line.strip()
            for line in ignored_text.get("1.0", "end").splitlines()
            if line.strip()
        ]

        if not output_folder:
            status.configure(text="Choose a valid output folder before saving.")
            return

        new_settings = {
            "output_folder": output_folder,
            "default_import_mode": import_mode_menu.get(),
            "duplicate_handling": duplicate_menu.get(),
            "ignored_folders": ignored_folders,
        }

        try:
            Path(output_folder).mkdir(parents=True, exist_ok=True)
            save_settings(new_settings)
        except OSError as error:
            status.configure(text=f"Could not save settings.\n\nError: {error}")
            return

        status.configure(
            text=(
                "✔ Settings saved\n\n"
                f"Configuration file:\n{SETTINGS_FILE}"
            )
        )

    save_button = ctk.CTkButton(
        parent,
        text="Save Settings",
        command=save_current_settings,
        width=220,
        height=42,
    )
    save_button.pack(pady=(10, 0))

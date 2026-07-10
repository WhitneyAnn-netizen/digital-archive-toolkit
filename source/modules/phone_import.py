import csv
import hashlib
import os
import shutil
import subprocess
import threading
from datetime import datetime
from pathlib import Path
from tkinter import filedialog, messagebox

import customtkinter as ctk


PHOTO_EXTENSIONS = {
    ".jpg", ".jpeg", ".png", ".gif", ".bmp", ".tif", ".tiff", ".heic", ".webp"
}

VIDEO_EXTENSIONS = {
    ".mp4", ".mov", ".avi", ".mkv", ".m4v", ".wmv", ".3gp"
}

MEDIA_EXTENSIONS = PHOTO_EXTENSIONS.union(VIDEO_EXTENSIONS)

PROJECT_OUTPUT_FOLDER = Path(r"C:\Archive\Projects\Digital Archive Toolkit\output")
PHONE_REPORTS_FOLDER = PROJECT_OUTPUT_FOLDER / "Phone Import Reports"

COMMON_PHONE_FOLDERS = [
    "DCIM", "Pictures", "Movies", "Camera", "Screenshots", "Download", "Downloads"
]

LAST_PHONE_SOURCE = {"path": str(Path.home())}
LAST_LIBRARY_FOLDER = {"path": str(Path.home())}


def ensure_folder(path):
    Path(path).mkdir(parents=True, exist_ok=True)


def open_folder(path):
    ensure_folder(path)
    subprocess.Popen(["explorer", str(path)])


def is_media_file(path):
    return Path(path).suffix.lower() in MEDIA_EXTENSIONS


def media_type_for(path):
    suffix = Path(path).suffix.lower()
    if suffix in PHOTO_EXTENSIONS:
        return "Photo"
    if suffix in VIDEO_EXTENSIONS:
        return "Video"
    return "Other"


def format_bytes(size):
    size = float(size)
    for unit in ["B", "KB", "MB", "GB", "TB"]:
        if size < 1024:
            return f"{size:.1f} {unit}"
        size /= 1024
    return f"{size:.1f} PB"


def safe_stat(path):
    try:
        return Path(path).stat()
    except Exception:
        return None


def file_hash(path, cancel_event=None, chunk_size=1024 * 1024):
    hasher = hashlib.sha256()
    with open(path, "rb") as file:
        while True:
            if cancel_event and cancel_event.is_set():
                return None
            chunk = file.read(chunk_size)
            if not chunk:
                break
            hasher.update(chunk)
    return hasher.hexdigest()


def destination_folder_for(library_folder, source_file):
    stat = safe_stat(source_file)
    year = datetime.fromtimestamp(stat.st_mtime).strftime("%Y") if stat else "Unknown Year"
    media_type = media_type_for(source_file)
    return Path(library_folder) / year / f"{media_type}s"


def unique_destination_path(destination_folder, filename):
    destination_folder = Path(destination_folder)
    base = Path(filename).stem
    suffix = Path(filename).suffix
    candidate = destination_folder / filename
    counter = 1
    while candidate.exists():
        candidate = destination_folder / f"{base}_{counter}{suffix}"
        counter += 1
    return candidate


def scan_media_files(folder_path, cancel_event):
    media_files = []
    for root, dirs, files in os.walk(folder_path):
        if cancel_event.is_set():
            break
        for filename in files:
            if cancel_event.is_set():
                break
            file_path = Path(root) / filename
            if is_media_file(file_path):
                media_files.append(file_path)
    return media_files


def find_suggested_phone_folders(root_folder):
    root_folder = Path(root_folder)
    found = []
    if not root_folder.exists():
        return found
    try:
        for current_root, dirs, files in os.walk(root_folder):
            current_path = Path(current_root)
            if current_path.name in COMMON_PHONE_FOLDERS:
                found.append(current_path)
            if len(current_path.parts) - len(root_folder.parts) >= 4:
                dirs[:] = []
    except Exception:
        pass

    unique = []
    seen = set()
    for folder in found:
        key = str(folder).lower()
        if key not in seen:
            unique.append(folder)
            seen.add(key)
    return unique


def load_existing_hashes(library_folder, cancel_event, status_callback=None):
    existing_hashes = {}
    library_folder = Path(library_folder)
    if not library_folder.exists():
        return existing_hashes

    existing_files = scan_media_files(library_folder, cancel_event)
    total = len(existing_files)
    for index, file_path in enumerate(existing_files, start=1):
        if cancel_event.is_set():
            break
        try:
            hash_value = file_hash(file_path, cancel_event)
            if hash_value:
                existing_hashes.setdefault(hash_value, []).append(str(file_path))
        except Exception:
            pass
        if status_callback:
            status_callback(index, total)
    return existing_hashes


def write_phone_import_report(rows):
    ensure_folder(PHONE_REPORTS_FOLDER)
    timestamp = datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
    report_path = PHONE_REPORTS_FOLDER / f"phone_import_report_{timestamp}.csv"
    fieldnames = [
        "Action", "Reason", "Source Path", "Destination Path", "File Name",
        "Folder", "Media Type", "Extension", "Size Bytes", "Size Readable",
        "SHA256 Hash", "Modified Time",
    ]
    with open(report_path, "w", newline="", encoding="utf-8") as csvfile:
        writer = csv.DictWriter(csvfile, fieldnames=fieldnames)
        writer.writeheader()
        for row in rows:
            writer.writerow(row)
    return report_path


def run_phone_import(source_folders, library_folder, copy_mode, cancel_event, progress_callback, status_callback):
    rows = []
    status_callback("Scanning selected phone folders...")
    all_source_files = []
    for folder in source_folders:
        if cancel_event.is_set():
            return rows, True, None
        all_source_files.extend(scan_media_files(folder, cancel_event))

    unique_files = []
    seen_paths = set()
    for file_path in all_source_files:
        key = str(file_path).lower()
        if key not in seen_paths:
            unique_files.append(file_path)
            seen_paths.add(key)

    status_callback("Checking master library for existing copies...")
    existing_hashes = load_existing_hashes(
        library_folder,
        cancel_event,
        lambda current, total: status_callback(f"Checking master library... {current} of {total}"),
    )

    seen_this_run = {}
    total = len(unique_files)
    for index, source_file in enumerate(unique_files, start=1):
        if cancel_event.is_set():
            break

        stat = safe_stat(source_file)
        size_bytes = stat.st_size if stat else 0
        modified_time = datetime.fromtimestamp(stat.st_mtime).isoformat(sep=" ", timespec="seconds") if stat else ""

        row = {
            "Action": "", "Reason": "", "Source Path": str(source_file),
            "Destination Path": "", "File Name": source_file.name,
            "Folder": str(source_file.parent), "Media Type": media_type_for(source_file),
            "Extension": source_file.suffix.lower(), "Size Bytes": size_bytes,
            "Size Readable": format_bytes(size_bytes), "SHA256 Hash": "",
            "Modified Time": modified_time,
        }

        try:
            hash_value = file_hash(source_file, cancel_event)
            row["SHA256 Hash"] = hash_value or ""
            if cancel_event.is_set():
                break

            if hash_value in existing_hashes:
                row["Action"] = "Skipped"
                row["Reason"] = "Duplicate already exists in master library"
                row["Destination Path"] = existing_hashes[hash_value][0]
                rows.append(row)
                progress_callback(index, total)
                continue

            if hash_value in seen_this_run:
                row["Action"] = "Skipped"
                row["Reason"] = "Duplicate found earlier in this phone import"
                row["Destination Path"] = seen_this_run[hash_value]
                rows.append(row)
                progress_callback(index, total)
                continue

            destination_folder = destination_folder_for(library_folder, source_file)
            ensure_folder(destination_folder)
            destination_path = unique_destination_path(destination_folder, source_file.name)

            if copy_mode == "Copy files":
                shutil.copy2(source_file, destination_path)
                row["Action"] = "Copied"
            else:
                shutil.move(source_file, destination_path)
                row["Action"] = "Moved"

            row["Reason"] = "Imported from phone"
            row["Destination Path"] = str(destination_path)
            existing_hashes.setdefault(hash_value, []).append(str(destination_path))
            seen_this_run[hash_value] = str(destination_path)
        except Exception as error:
            row["Action"] = "Error"
            row["Reason"] = str(error)

        rows.append(row)
        progress_callback(index, total)

    cancelled = cancel_event.is_set()
    report_path = write_phone_import_report(rows) if rows else None
    return rows, cancelled, report_path


def show_phone_import_screen(parent):
    for widget in parent.winfo_children():
        widget.destroy()

    selected_root = {"path": None}
    selected_library = {"path": None}
    selected_folders = []
    folder_checkboxes = []
    cancel_event = threading.Event()

    title = ctk.CTkLabel(parent, text="Phones", font=("Segoe UI", 28, "bold"))
    title.pack(pady=(20, 8))

    instructions = ctk.CTkLabel(
        parent,
        text="Import photos and videos from a connected phone or phone backup folder. Use Copy mode while testing.",
        font=("Segoe UI", 16),
        justify="center",
        wraplength=850,
    )
    instructions.pack(pady=(0, 8))

    status_box = ctk.CTkLabel(
        parent,
        text="Choose a phone folder, then choose your master library folder.",
        justify="left",
        font=("Segoe UI", 15),
        wraplength=900,
    )
    status_box.pack(pady=8)

    options_frame = ctk.CTkFrame(parent, fg_color="transparent")
    options_frame.pack(pady=4)

    copy_mode_var = ctk.StringVar(value="Copy files")
    copy_mode_menu = ctk.CTkOptionMenu(options_frame, values=["Copy files", "Move files"], variable=copy_mode_var, width=190, height=38)
    copy_mode_menu.grid(row=0, column=0, padx=8, pady=6)

    progress_bar = ctk.CTkProgressBar(parent, width=650)
    progress_bar.set(0)
    progress_bar.pack(pady=(8, 8))

    folder_frame_label = ctk.CTkLabel(parent, text="Suggested phone folders:", font=("Segoe UI", 16, "bold"))
    folder_frame_label.pack(pady=(6, 2))

    folder_scroll = ctk.CTkScrollableFrame(parent, width=850, height=155)
    folder_scroll.pack(pady=(0, 8))

    button_row = ctk.CTkFrame(parent, fg_color="transparent")
    button_row.pack(pady=6)

    bottom_row = ctk.CTkFrame(parent, fg_color="transparent")
    bottom_row.pack(pady=(6, 0))

    def refresh_status(extra=None):
        root = selected_root["path"] or "Not selected"
        library = selected_library["path"] or "Not selected"
        selected_count = sum(1 for item in selected_folders if item["enabled"].get())
        text = (
            f"Phone/source folder:\n{root}\n\n"
            f"Master library folder:\n{library}\n\n"
            f"Selected folders: {selected_count}\n"
            f"Mode: {copy_mode_var.get()}"
        )
        if extra:
            text = f"{extra}\n\n{text}"
        status_box.configure(text=text)

    def clear_folder_list():
        selected_folders.clear()
        folder_checkboxes.clear()
        for widget in folder_scroll.winfo_children():
            widget.destroy()

    def add_folder_checkbox(folder_path, checked=True):
        enabled = ctk.BooleanVar(value=checked)
        selected_folders.append({"path": str(folder_path), "enabled": enabled})
        checkbox = ctk.CTkCheckBox(
            folder_scroll,
            text=str(folder_path),
            variable=enabled,
            command=lambda: refresh_status(),
            font=("Segoe UI", 13),
        )
        checkbox.pack(anchor="w", padx=8, pady=4)
        folder_checkboxes.append(checkbox)

    def set_buttons(is_running):
        state = "disabled" if is_running else "normal"
        choose_phone_button.configure(state=state)
        choose_library_button.configure(state=state)
        add_folder_button.configure(state=state)
        import_button.configure(state=state)
        copy_mode_menu.configure(state=state)
        cancel_button.configure(state="normal" if is_running else "disabled")
        reports_button.configure(state=state)
        library_button.configure(state=state if selected_library["path"] else "disabled")
        for checkbox in folder_checkboxes:
            checkbox.configure(state=state)

    def choose_phone_folder():
        folder_path = filedialog.askdirectory(initialdir=LAST_PHONE_SOURCE["path"], title="Choose Phone, DCIM, or Phone Backup Folder")
        if not folder_path:
            return
        LAST_PHONE_SOURCE["path"] = folder_path
        selected_root["path"] = folder_path
        progress_bar.set(0)
        clear_folder_list()
        suggested = find_suggested_phone_folders(folder_path)
        if suggested:
            for folder in suggested:
                add_folder_checkbox(folder, checked=True)
            refresh_status("Phone/source folder selected. Suggested folders were found.")
        else:
            add_folder_checkbox(folder_path, checked=True)
            refresh_status("No common phone folders were found. The selected folder was added.")

    def add_custom_folder():
        folder_path = filedialog.askdirectory(initialdir=selected_root["path"] or LAST_PHONE_SOURCE["path"], title="Add Folder to Phone Import")
        if not folder_path:
            return
        add_folder_checkbox(folder_path, checked=True)
        refresh_status("Folder added.")

    def choose_library():
        folder_path = filedialog.askdirectory(initialdir=LAST_LIBRARY_FOLDER["path"], title="Choose Master Library Folder")
        if not folder_path:
            return
        LAST_LIBRARY_FOLDER["path"] = folder_path
        selected_library["path"] = folder_path
        library_button.configure(state="normal")
        progress_bar.set(0)
        refresh_status("Master library folder selected.")

    def update_progress(current, total):
        percent = current / total if total else 0
        def apply_update():
            progress_bar.set(percent)
            status_box.configure(text=f"Phone import running...\n\nFiles processed: {current} of {total}\n\nMaster library:\n{selected_library['path']}")
        parent.after(0, apply_update)

    def update_status(message):
        parent.after(0, lambda: status_box.configure(text=message))

    def finish_import(rows, cancelled, report_path):
        def apply_finish():
            set_buttons(False)
            copied = sum(1 for row in rows if row["Action"] == "Copied")
            moved = sum(1 for row in rows if row["Action"] == "Moved")
            skipped = sum(1 for row in rows if row["Action"] == "Skipped")
            errors = sum(1 for row in rows if row["Action"] == "Error")
            total_size = sum(int(row["Size Bytes"]) for row in rows if row["Action"] in {"Copied", "Moved"} and str(row["Size Bytes"]).isdigit())
            status = "Import cancelled." if cancelled else "✔ Phone Import Complete"
            progress_bar.set(1 if rows and not cancelled else progress_bar.get())
            status_box.configure(text=(
                f"{status}\n\n"
                f"Files reviewed: {len(rows)}\n"
                f"Copied: {copied}\n"
                f"Moved: {moved}\n"
                f"Duplicates skipped: {skipped}\n"
                f"Errors: {errors}\n"
                f"Imported size: {format_bytes(total_size)}\n\n"
                f"Report:\n{report_path if report_path else 'No report created'}"
            ))
        parent.after(0, apply_finish)

    def start_import():
        library_folder = selected_library["path"]
        folders_to_import = [item["path"] for item in selected_folders if item["enabled"].get()]
        if not folders_to_import:
            messagebox.showwarning("No folders selected", "Choose at least one phone folder to import.")
            return
        if not library_folder:
            messagebox.showwarning("Library folder needed", "Choose your master library folder first.")
            return
        if copy_mode_var.get() == "Move files":
            confirm = messagebox.askyesno(
                "Move files?",
                "Move mode removes files from the phone/source folder after importing.\n\nUse Copy mode if you are not completely sure.\n\nContinue with Move mode?",
            )
            if not confirm:
                return
        cancel_event.clear()
        progress_bar.set(0)
        set_buttons(True)
        status_box.configure(text="Starting phone import...")

        def worker():
            try:
                rows, cancelled, report_path = run_phone_import(
                    source_folders=folders_to_import,
                    library_folder=library_folder,
                    copy_mode=copy_mode_var.get(),
                    cancel_event=cancel_event,
                    progress_callback=update_progress,
                    status_callback=update_status,
                )
                finish_import(rows, cancelled, report_path)
            except Exception as error:
                parent.after(0, lambda: status_box.configure(text=f"Phone import failed.\n\nError: {error}"))
                parent.after(0, lambda: set_buttons(False))
        threading.Thread(target=worker, daemon=True).start()

    def cancel_import():
        cancel_event.set()
        cancel_button.configure(state="disabled")
        status_box.configure(text="Cancelling phone import...")

    choose_phone_button = ctk.CTkButton(button_row, text="Choose Phone Folder", command=choose_phone_folder, width=190, height=42)
    choose_phone_button.grid(row=0, column=0, padx=8, pady=8)

    add_folder_button = ctk.CTkButton(button_row, text="Add Folder", command=add_custom_folder, width=160, height=42)
    add_folder_button.grid(row=0, column=1, padx=8, pady=8)

    choose_library_button = ctk.CTkButton(button_row, text="Choose Library", command=choose_library, width=170, height=42)
    choose_library_button.grid(row=0, column=2, padx=8, pady=8)

    import_button = ctk.CTkButton(button_row, text="Start Import", command=start_import, width=160, height=42)
    import_button.grid(row=0, column=3, padx=8, pady=8)

    cancel_button = ctk.CTkButton(button_row, text="Cancel", command=cancel_import, width=140, height=42, state="disabled")
    cancel_button.grid(row=0, column=4, padx=8, pady=8)

    reports_button = ctk.CTkButton(bottom_row, text="Open Phone Reports", command=lambda: open_folder(PHONE_REPORTS_FOLDER), width=220, height=42)
    reports_button.grid(row=0, column=0, padx=8, pady=8)

    library_button = ctk.CTkButton(bottom_row, text="Open Master Library", command=lambda: open_folder(selected_library["path"]), width=220, height=42, state="disabled")
    library_button.grid(row=0, column=1, padx=8, pady=8)

    refresh_status()

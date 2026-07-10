import os
import shutil
import subprocess
import threading
from dataclasses import dataclass
from pathlib import Path
from tkinter import filedialog

import customtkinter as ctk

PHOTO_EXTENSIONS = {
    ".jpg", ".jpeg", ".png", ".gif", ".bmp", ".tif", ".tiff", ".heic", ".webp"
}
VIDEO_EXTENSIONS = {
    ".mp4", ".mov", ".avi", ".mkv", ".m4v", ".wmv", ".3gp"
}

OUTPUT_FOLDER = Path(r"C:\Archive\Projects\Digital Archive Toolkit\output")
EXTERNAL_DRIVE_OUTPUT = OUTPUT_FOLDER / "External Drives"
LAST_EXTERNAL_FOLDER = {"path": str(Path.home())}


@dataclass
class ExternalDriveScanResult:
    total_files: int = 0
    photos: int = 0
    videos: int = 0
    other: int = 0
    folders: int = 0

    @property
    def media(self):
        return self.photos + self.videos


@dataclass
class ExternalDriveImportResult:
    imported: int = 0
    skipped: int = 0
    renamed_duplicates: int = 0
    cancelled: bool = False


def ensure_output_folder():
    EXTERNAL_DRIVE_OUTPUT.mkdir(parents=True, exist_ok=True)


def open_output_folder():
    ensure_output_folder()
    subprocess.Popen(["explorer", str(EXTERNAL_DRIVE_OUTPUT)])


def is_photo(path):
    return Path(path).suffix.lower() in PHOTO_EXTENSIONS


def is_video(path):
    return Path(path).suffix.lower() in VIDEO_EXTENSIONS


def is_media(path):
    return is_photo(path) or is_video(path)


def safe_folder_name(name):
    cleaned = "".join("_" if char in '<>:"/\\|?*' else char for char in name).strip()
    return cleaned or "External Drive Import"


def unique_destination_path(folder, filename):
    destination = folder / filename

    if not destination.exists():
        return destination, False

    stem = destination.stem
    suffix = destination.suffix
    counter = 1

    while True:
        new_destination = folder / f"{stem}_{counter}{suffix}"
        if not new_destination.exists():
            return new_destination, True
        counter += 1


def scan_external_drive_folder(folder_path):
    result = ExternalDriveScanResult()
    folder_path = Path(folder_path)

    for root, dirs, files in os.walk(folder_path):
        result.folders += len(dirs)

        for filename in files:
            file_path = Path(root) / filename
            result.total_files += 1

            if is_photo(file_path):
                result.photos += 1
            elif is_video(file_path):
                result.videos += 1
            else:
                result.other += 1

    return result


def relative_output_folder(source_root, file_path):
    source_root = Path(source_root)
    file_path = Path(file_path)

    try:
        relative_parent = file_path.parent.relative_to(source_root)
    except ValueError:
        relative_parent = Path()

    drive_folder_name = safe_folder_name(source_root.name)
    return EXTERNAL_DRIVE_OUTPUT / drive_folder_name / relative_parent


def import_external_drive_media(source_folder, cancel_event, progress_callback):
    ensure_output_folder()
    result = ExternalDriveImportResult()
    source_folder = Path(source_folder)

    all_files = []
    for root, dirs, files in os.walk(source_folder):
        for filename in files:
            all_files.append(Path(root) / filename)

    total_files = len(all_files)

    for index, file_path in enumerate(all_files, start=1):
        if cancel_event.is_set():
            result.cancelled = True
            break

        if not is_media(file_path):
            result.skipped += 1
            progress_callback(index, total_files, result)
            continue

        folder = relative_output_folder(source_folder, file_path)
        folder.mkdir(parents=True, exist_ok=True)

        destination, renamed = unique_destination_path(folder, file_path.name)

        if renamed:
            result.renamed_duplicates += 1

        shutil.copy2(file_path, destination)
        result.imported += 1
        progress_callback(index, total_files, result)

    return result


def show_external_drive_screen(parent):
    for widget in parent.winfo_children():
        widget.destroy()

    selected_folder = {"path": None}
    scan_result = {"value": None}
    cancel_event = threading.Event()
    worker_thread = {"value": None}

    title = ctk.CTkLabel(
        parent,
        text="External Drive Import",
        font=("Segoe UI", 28, "bold"),
    )
    title.pack(pady=(25, 10))

    instructions = ctk.CTkLabel(
        parent,
        text=(
            "Choose a folder from an external drive.\n"
            "This scans and imports photos and videos while preserving folders."
        ),
        font=("Segoe UI", 16),
        justify="center",
        wraplength=700,
    )
    instructions.pack(pady=(0, 10))

    results = ctk.CTkLabel(
        parent,
        text="No external drive folder selected yet.",
        justify="left",
        font=("Segoe UI", 15),
        wraplength=750,
    )
    results.pack(pady=15)

    progress_bar = ctk.CTkProgressBar(parent, width=500)
    progress_bar.set(0)
    progress_bar.pack(pady=(5, 10))

    button_row = ctk.CTkFrame(parent, fg_color="transparent")
    button_row.pack(pady=10)

    def set_buttons(is_importing):
        choose_button.configure(state="disabled" if is_importing else "normal")
        import_button.configure(state="disabled" if is_importing else "normal")
        open_button.configure(state="disabled" if is_importing else "normal")
        cancel_button.configure(state="normal" if is_importing else "disabled")

    def safe_configure(widget, **kwargs):
        parent.after(0, lambda: widget.configure(**kwargs))

    def choose_external_folder():
        folder_path = filedialog.askdirectory(
            initialdir=LAST_EXTERNAL_FOLDER["path"],
            title="Choose External Drive Folder",
        )

        if not folder_path:
            return

        LAST_EXTERNAL_FOLDER["path"] = folder_path
        selected_folder["path"] = folder_path
        progress_bar.set(0)

        try:
            found = scan_external_drive_folder(folder_path)
            scan_result["value"] = found
        except Exception as error:
            selected_folder["path"] = None
            scan_result["value"] = None
            results.configure(text=f"Could not scan the external drive folder.\n\nError: {error}")
            return

        results.configure(
            text=(
                f"Folder:\n{folder_path}\n\n"
                f"Photos found: {found.photos}\n"
                f"Videos found: {found.videos}\n"
                f"Other files: {found.other}\n"
                f"Subfolders found: {found.folders}\n"
                f"Total files: {found.total_files}\n\n"
                "Ready to import photos and videos."
            )
        )

    def update_progress(current, total, import_result):
        percent = current / total if total else 0

        def apply_update():
            progress_bar.set(percent)
            results.configure(
                text=(
                    "Importing from external drive...\n\n"
                    f"Files checked: {current} of {total}\n"
                    f"Media files imported: {import_result.imported}\n"
                    f"Non-media files skipped: {import_result.skipped}\n"
                    f"Duplicate names renamed: {import_result.renamed_duplicates}"
                )
            )

        parent.after(0, apply_update)

    def finish_import(import_result):
        def apply_finish():
            set_buttons(False)

            if import_result.cancelled:
                results.configure(
                    text=(
                        "External drive import cancelled.\n\n"
                        f"Media files imported before cancel: {import_result.imported}\n"
                        f"Non-media files skipped: {import_result.skipped}\n"
                        f"Duplicate names renamed: {import_result.renamed_duplicates}\n\n"
                        f"Output folder:\n{EXTERNAL_DRIVE_OUTPUT}"
                    )
                )
                return

            progress_bar.set(1)
            results.configure(
                text=(
                    "✔ External Drive Import Complete\n\n"
                    f"Media files imported: {import_result.imported}\n"
                    f"Non-media files skipped: {import_result.skipped}\n"
                    f"Duplicate names renamed: {import_result.renamed_duplicates}\n\n"
                    f"Output folder:\n{EXTERNAL_DRIVE_OUTPUT}\n\n"
                    "Use the Open External Drive Output button when you want to view the files."
                )
            )

        parent.after(0, apply_finish)

    def import_external_drive():
        folder_path = selected_folder["path"]

        if not folder_path:
            results.configure(text="Please choose an external drive folder first.")
            return

        if scan_result["value"] and scan_result["value"].media == 0:
            results.configure(text="No photos or videos were found in this folder.")
            return

        cancel_event.clear()
        progress_bar.set(0)
        set_buttons(True)
        results.configure(text="Starting external drive import...")

        def worker():
            try:
                import_result = import_external_drive_media(folder_path, cancel_event, update_progress)
            except Exception as error:
                parent.after(0, lambda: results.configure(text=f"External drive import failed.\n\nError: {error}"))
                parent.after(0, lambda: set_buttons(False))
                return

            finish_import(import_result)

        worker_thread["value"] = threading.Thread(target=worker, daemon=True)
        worker_thread["value"].start()

    def cancel_import():
        cancel_event.set()
        safe_configure(cancel_button, state="disabled")
        safe_configure(results, text="Cancelling after the current file finishes...")

    choose_button = ctk.CTkButton(
        button_row,
        text="Choose External Folder",
        command=choose_external_folder,
        width=210,
        height=42,
    )
    choose_button.grid(row=0, column=0, padx=8, pady=8)

    import_button = ctk.CTkButton(
        button_row,
        text="Import Photos/Videos",
        command=import_external_drive,
        width=210,
        height=42,
    )
    import_button.grid(row=0, column=1, padx=8, pady=8)

    cancel_button = ctk.CTkButton(
        button_row,
        text="Cancel",
        command=cancel_import,
        width=210,
        height=42,
        state="disabled",
    )
    cancel_button.grid(row=0, column=2, padx=8, pady=8)

    open_button = ctk.CTkButton(
        parent,
        text="Open External Drive Output",
        command=open_output_folder,
        width=260,
        height=42,
    )
    open_button.pack(pady=(10, 0))

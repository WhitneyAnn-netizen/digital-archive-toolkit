import csv
import hashlib
import os
import subprocess
import threading
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path
from tkinter import filedialog

import customtkinter as ctk

from modules.settings import get_setting

PHOTO_EXTENSIONS = {
    ".jpg", ".jpeg", ".png", ".gif", ".bmp", ".tif", ".tiff", ".heic", ".webp"
}
VIDEO_EXTENSIONS = {
    ".mp4", ".mov", ".avi", ".mkv", ".m4v", ".wmv", ".3gp"
}

DEFAULT_OUTPUT_FOLDER = Path(
    r"C:\Archive\Projects\Digital Archive Toolkit\output"
)
LAST_DUPLICATE_FOLDER = {"path": str(Path.home())}


def get_output_folder():
    configured = get_setting("output_folder", str(DEFAULT_OUTPUT_FOLDER))
    configured_path = Path(str(configured)).expanduser()

    try:
        return configured_path.resolve()
    except OSError:
        return configured_path


def get_duplicate_output_folder():
    return get_output_folder() / "Duplicate Reports"


def get_ignored_folder_names():
    configured = get_setting("ignored_folders", [])

    return {
        str(name).strip().lower()
        for name in configured
        if str(name).strip()
    }


@dataclass
class DuplicateScanResult:
    files_checked: int = 0
    media_files: int = 0
    duplicate_groups: int = 0
    duplicate_files: int = 0
    wasted_bytes: int = 0
    cancelled: bool = False
    report_path: Path | None = None


def ensure_output_folder():
    get_duplicate_output_folder().mkdir(parents=True, exist_ok=True)


def open_output_folder():
    ensure_output_folder()
    os.startfile(str(get_duplicate_output_folder()))


def is_media(path):
    return Path(path).suffix.lower() in PHOTO_EXTENSIONS.union(VIDEO_EXTENSIONS)


def file_hash(path, cancel_event, chunk_size=1024 * 1024):
    hasher = hashlib.sha256()

    with open(path, "rb") as file:
        while True:
            if cancel_event.is_set():
                return None

            chunk = file.read(chunk_size)
            if not chunk:
                break

            hasher.update(chunk)

    return hasher.hexdigest()


def format_bytes(size):
    size = float(size)
    for unit in ["B", "KB", "MB", "GB", "TB"]:
        if size < 1024:
            return f"{size:.1f} {unit}"
        size /= 1024
    return f"{size:.1f} PB"


def collect_media_files(folder_path, cancel_event):
    media_files = []

    ignored_folders = get_ignored_folder_names()

    for root, dirs, files in os.walk(folder_path):
        if cancel_event.is_set():
            break

        dirs[:] = [
            folder_name
            for folder_name in dirs
            if folder_name.lower() not in ignored_folders
        ]

        for filename in files:
            path = Path(root) / filename
            if is_media(path):
                media_files.append(path)

    return media_files


def write_duplicate_report(duplicate_sets):
    ensure_output_folder()
    report_path = get_duplicate_output_folder() / "duplicate_report.csv"

    with open(report_path, "w", newline="", encoding="utf-8") as csvfile:
        writer = csv.writer(csvfile)
        writer.writerow([
            "Group",
            "File Path",
            "File Name",
            "Size Bytes",
            "Size Readable",
            "Hash",
        ])

        for group_number, (hash_value, files) in enumerate(duplicate_sets.items(), start=1):
            for file_path in files:
                try:
                    size = file_path.stat().st_size
                except Exception:
                    size = 0

                writer.writerow([
                    group_number,
                    str(file_path),
                    file_path.name,
                    size,
                    format_bytes(size),
                    hash_value,
                ])

    return report_path


def find_duplicates(folder_path, cancel_event, progress_callback):
    result = DuplicateScanResult()
    folder_path = Path(folder_path)

    media_files = collect_media_files(folder_path, cancel_event)
    result.media_files = len(media_files)

    size_groups = defaultdict(list)

    for path in media_files:
        if cancel_event.is_set():
            result.cancelled = True
            return result

        try:
            size_groups[path.stat().st_size].append(path)
        except Exception:
            continue

    possible_duplicates = [
        path
        for files in size_groups.values()
        if len(files) > 1
        for path in files
    ]

    total = len(possible_duplicates)

    hash_groups = defaultdict(list)

    for index, path in enumerate(possible_duplicates, start=1):
        if cancel_event.is_set():
            result.cancelled = True
            break

        hash_value = file_hash(path, cancel_event)

        if hash_value is None:
            result.cancelled = True
            break

        hash_groups[hash_value].append(path)
        result.files_checked = index
        progress_callback(index, total, result)

    duplicate_sets = {
        hash_value: files
        for hash_value, files in hash_groups.items()
        if len(files) > 1
    }

    result.duplicate_groups = len(duplicate_sets)
    result.duplicate_files = sum(len(files) for files in duplicate_sets.values())

    wasted = 0
    for files in duplicate_sets.values():
        sizes = []
        for file_path in files:
            try:
                sizes.append(file_path.stat().st_size)
            except Exception:
                sizes.append(0)

        if sizes:
            wasted += sum(sizes) - max(sizes)

    result.wasted_bytes = wasted

    if duplicate_sets and not result.cancelled:
        result.report_path = write_duplicate_report(duplicate_sets)

    return result


def show_duplicate_finder_screen(parent):
    for widget in parent.winfo_children():
        widget.destroy()

    selected_folder = {"path": None}
    cancel_event = threading.Event()
    worker_thread = {"value": None}

    title = ctk.CTkLabel(
        parent,
        text="Duplicate Finder",
        font=("Segoe UI", 28, "bold"),
    )
    title.pack(pady=(25, 10))

    instructions = ctk.CTkLabel(
        parent,
        text=(
            "Choose a folder to scan for duplicate photos and videos.\n"
            "This is read-only, uses your saved output folder, and skips folders listed in Settings."
        ),
        font=("Segoe UI", 16),
        justify="center",
        wraplength=750,
    )
    instructions.pack(pady=(0, 10))

    results = ctk.CTkLabel(
        parent,
        text=(
            "No folder selected yet.\n\n"
            f"Duplicate reports folder:\n{get_duplicate_output_folder()}"
        ),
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

    def set_buttons(is_scanning):
        choose_button.configure(state="disabled" if is_scanning else "normal")
        scan_button.configure(state="disabled" if is_scanning else "normal")
        open_button.configure(state="disabled" if is_scanning else "normal")
        cancel_button.configure(state="normal" if is_scanning else "disabled")

    def choose_folder():
        folder_path = filedialog.askdirectory(
            initialdir=LAST_DUPLICATE_FOLDER["path"],
            title="Choose Folder to Scan for Duplicates",
        )

        if not folder_path:
            return

        LAST_DUPLICATE_FOLDER["path"] = folder_path
        selected_folder["path"] = folder_path
        progress_bar.set(0)

        results.configure(
            text=(
                f"Folder selected:\n{folder_path}\n\n"
                f"Duplicate reports folder:\n{get_duplicate_output_folder()}\n\n"
                "Ready to scan for duplicate photos and videos."
            )
        )

    def update_progress(current, total, scan_result):
        percent = current / total if total else 0

        def apply_update():
            progress_bar.set(percent)
            results.configure(
                text=(
                    "Scanning for duplicates...\n\n"
                    f"Possible duplicate files checked: {current} of {total}\n"
                    f"Media files found: {scan_result.media_files}"
                )
            )

        parent.after(0, apply_update)

    def finish_scan(scan_result):
        def apply_finish():
            set_buttons(False)

            if scan_result.cancelled:
                results.configure(
                    text=(
                        "Duplicate scan cancelled.\n\n"
                        f"Media files found: {scan_result.media_files}\n"
                        f"Possible duplicate files checked: {scan_result.files_checked}"
                    )
                )
                return

            progress_bar.set(1)

            if scan_result.duplicate_groups == 0:
                results.configure(
                    text=(
                        "✔ Duplicate Scan Complete\n\n"
                        f"Media files found: {scan_result.media_files}\n"
                        "Duplicate groups found: 0\n\n"
                        "No duplicate media files were found."
                    )
                )
                return

            results.configure(
                text=(
                    "✔ Duplicate Scan Complete\n\n"
                    f"Media files found: {scan_result.media_files}\n"
                    f"Duplicate groups found: {scan_result.duplicate_groups}\n"
                    f"Duplicate files found: {scan_result.duplicate_files}\n"
                    f"Estimated recoverable space: {format_bytes(scan_result.wasted_bytes)}\n\n"
                    f"CSV report:\n{scan_result.report_path}\n\n"
                    "No files were deleted."
                )
            )

        parent.after(0, apply_finish)

    def scan_for_duplicates():
        folder_path = selected_folder["path"]

        if not folder_path:
            results.configure(text="Please choose a folder first.")
            return

        cancel_event.clear()
        progress_bar.set(0)
        set_buttons(True)
        results.configure(text="Starting duplicate scan...")

        def worker():
            try:
                scan_result = find_duplicates(folder_path, cancel_event, update_progress)
            except Exception as error:
                parent.after(0, lambda: results.configure(text=f"Duplicate scan failed.\n\nError: {error}"))
                parent.after(0, lambda: set_buttons(False))
                return

            finish_scan(scan_result)

        worker_thread["value"] = threading.Thread(target=worker, daemon=True)
        worker_thread["value"].start()

    def cancel_scan():
        cancel_event.set()
        cancel_button.configure(state="disabled")
        results.configure(text="Cancelling duplicate scan now...")

    choose_button = ctk.CTkButton(
        button_row,
        text="Choose Folder",
        command=choose_folder,
        width=190,
        height=42,
    )
    choose_button.grid(row=0, column=0, padx=8, pady=8)

    scan_button = ctk.CTkButton(
        button_row,
        text="Scan for Duplicates",
        command=scan_for_duplicates,
        width=190,
        height=42,
    )
    scan_button.grid(row=0, column=1, padx=8, pady=8)

    cancel_button = ctk.CTkButton(
        button_row,
        text="Cancel",
        command=cancel_scan,
        width=190,
        height=42,
        state="disabled",
    )
    cancel_button.grid(row=0, column=2, padx=8, pady=8)

    open_button = ctk.CTkButton(
        parent,
        text="Open Duplicate Reports",
        command=open_output_folder,
        width=240,
        height=42,
    )
    open_button.pack(pady=(10, 0))

import csv
import os
import subprocess
import threading
from datetime import datetime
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
METADATA_OUTPUT = OUTPUT_FOLDER / "Metadata Reports"

LAST_METADATA_FOLDER = {"path": str(Path.home())}
LAST_OUTPUT_FOLDER = {"path": str(METADATA_OUTPUT)}


def ensure_output_folder(folder_path=None):
    output_path = Path(folder_path) if folder_path else METADATA_OUTPUT
    output_path.mkdir(parents=True, exist_ok=True)
    return output_path


def open_folder(folder_path):
    output_path = ensure_output_folder(folder_path)
    subprocess.Popen(["explorer", str(output_path)])


def is_media_file(path):
    return Path(path).suffix.lower() in PHOTO_EXTENSIONS.union(VIDEO_EXTENSIONS)


def get_media_type(path):
    extension = Path(path).suffix.lower()

    if extension in PHOTO_EXTENSIONS:
        return "Photo"

    if extension in VIDEO_EXTENSIONS:
        return "Video"

    return "Unknown"


def format_bytes(size):
    try:
        size = float(size)
    except Exception:
        size = 0.0

    for unit in ["B", "KB", "MB", "GB", "TB"]:
        if size < 1024:
            return f"{size:.1f} {unit}"
        size /= 1024

    return f"{size:.1f} PB"


def format_timestamp(timestamp):
    if timestamp in ("", None):
        return ""

    try:
        return datetime.fromtimestamp(timestamp).strftime("%Y-%m-%d %I:%M:%S %p")
    except Exception:
        return ""


def safe_stat(path):
    try:
        return path.stat()
    except Exception:
        return None


def make_report_filename():
    timestamp = datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
    return f"metadata_report_{timestamp}.csv"


def scan_media_files(folder_path, cancel_event, progress_callback):
    folder_path = Path(folder_path)
    media_files = []

    for root, dirs, files in os.walk(folder_path):
        if cancel_event.is_set():
            break

        dirs[:] = [folder for folder in dirs if not folder.startswith(".")]

        for filename in files:
            if cancel_event.is_set():
                break

            file_path = Path(root) / filename

            if is_media_file(file_path):
                media_files.append(file_path)

    total = len(media_files)
    rows = []

    for index, file_path in enumerate(media_files, start=1):
        if cancel_event.is_set():
            break

        stat = safe_stat(file_path)

        if stat:
            size_bytes = stat.st_size
            created_timestamp = stat.st_ctime
            modified_timestamp = stat.st_mtime
        else:
            size_bytes = 0
            created_timestamp = ""
            modified_timestamp = ""

        rows.append({
            "File Path": str(file_path),
            "Folder": str(file_path.parent),
            "File Name": file_path.name,
            "Base Name": file_path.stem,
            "Extension": file_path.suffix.lower(),
            "Media Type": get_media_type(file_path),
            "Size Bytes": size_bytes,
            "Size Readable": format_bytes(size_bytes),
            "Created Date": format_timestamp(created_timestamp),
            "Modified Date": format_timestamp(modified_timestamp),
        })

        progress_callback(index, total)

    return rows, cancel_event.is_set()


def write_metadata_report(rows, output_folder):
    output_path = ensure_output_folder(output_folder)
    report_path = output_path / make_report_filename()

    fieldnames = [
        "File Path",
        "Folder",
        "File Name",
        "Base Name",
        "Extension",
        "Media Type",
        "Size Bytes",
        "Size Readable",
        "Created Date",
        "Modified Date",
    ]

    with open(report_path, "w", newline="", encoding="utf-8-sig") as csvfile:
        writer = csv.DictWriter(csvfile, fieldnames=fieldnames)
        writer.writeheader()

        for row in rows:
            writer.writerow(row)

    return report_path


def show_metadata_import_screen(parent):
    for widget in parent.winfo_children():
        widget.destroy()

    selected_folder = {"path": None}
    selected_output_folder = {"path": str(METADATA_OUTPUT)}
    last_report = {"path": None}
    scan_thread = {"thread": None}
    cancel_event = threading.Event()

    title = ctk.CTkLabel(
        parent,
        text="Metadata",
        font=("Segoe UI", 28, "bold"),
    )
    title.pack(pady=(25, 10))

    instructions = ctk.CTkLabel(
        parent,
        text=(
            "Choose a folder to scan photo and video metadata basics.\n"
            "This is read-only. It creates a CSV report and does not change your files."
        ),
        font=("Segoe UI", 16),
        justify="center",
        wraplength=760,
    )
    instructions.pack(pady=(0, 10))

    results = ctk.CTkLabel(
        parent,
        text="No folder selected yet.",
        justify="left",
        font=("Segoe UI", 15),
        wraplength=780,
    )
    results.pack(pady=15)

    progress_bar = ctk.CTkProgressBar(parent, width=520)
    progress_bar.set(0)
    progress_bar.pack(pady=(5, 10))

    button_row = ctk.CTkFrame(parent, fg_color="transparent")
    button_row.pack(pady=10)

    output_row = ctk.CTkFrame(parent, fg_color="transparent")
    output_row.pack(pady=(4, 10))

    def set_buttons(is_scanning):
        choose_button.configure(state="disabled" if is_scanning else "normal")
        output_button.configure(state="disabled" if is_scanning else "normal")
        scan_button.configure(state="disabled" if is_scanning else "normal")
        open_button.configure(state="disabled" if is_scanning else "normal")
        cancel_button.configure(state="normal" if is_scanning else "disabled")

    def show_ready_message():
        folder_text = selected_folder["path"] or "Not selected"
        output_text = selected_output_folder["path"] or str(METADATA_OUTPUT)

        results.configure(
            text=(
                f"Folder to scan:\n{folder_text}\n\n"
                f"CSV output folder:\n{output_text}\n\n"
                "Ready to scan metadata basics."
            )
        )

    def choose_folder():
        folder_path = filedialog.askdirectory(
            initialdir=LAST_METADATA_FOLDER["path"],
            title="Choose Folder to Scan Metadata",
        )

        if not folder_path:
            return

        LAST_METADATA_FOLDER["path"] = folder_path
        selected_folder["path"] = folder_path
        progress_bar.set(0)
        show_ready_message()

    def choose_output_folder():
        folder_path = filedialog.askdirectory(
            initialdir=LAST_OUTPUT_FOLDER["path"],
            title="Choose Folder for Metadata CSV Report",
        )

        if not folder_path:
            return

        LAST_OUTPUT_FOLDER["path"] = folder_path
        selected_output_folder["path"] = folder_path
        progress_bar.set(0)
        show_ready_message()

    def update_progress(current, total):
        percent = current / total if total else 0

        def apply_update():
            progress_bar.set(percent)
            results.configure(
                text=(
                    "Scanning metadata...\n\n"
                    f"Media files processed: {current} of {total}"
                )
            )

        parent.after(0, apply_update)

    def finish_scan(rows, cancelled, report_path=None):
        def apply_finish():
            set_buttons(False)

            if cancelled:
                results.configure(
                    text=(
                        "Metadata scan cancelled.\n\n"
                        f"Media files processed before cancel: {len(rows)}\n"
                        "No CSV report was created for this cancelled scan."
                    )
                )
                return

            progress_bar.set(1)

            photo_count = sum(1 for row in rows if row["Media Type"] == "Photo")
            video_count = sum(1 for row in rows if row["Media Type"] == "Video")
            total_size = sum(int(row["Size Bytes"]) for row in rows)

            if report_path:
                last_report["path"] = str(report_path)
                report_text = str(report_path)
            else:
                report_text = "No report created because no media files were found."

            results.configure(
                text=(
                    "✔ Metadata Scan Complete\n\n"
                    f"Media files found: {len(rows)}\n"
                    f"Photos found: {photo_count}\n"
                    f"Videos found: {video_count}\n"
                    f"Total media size: {format_bytes(total_size)}\n\n"
                    f"CSV report:\n{report_text}\n\n"
                    "No files were changed."
                )
            )

        parent.after(0, apply_finish)

    def scan_metadata():
        folder_path = selected_folder["path"]
        output_folder = selected_output_folder["path"]

        if not folder_path:
            results.configure(text="Please choose a folder first.")
            return

        if not output_folder:
            selected_output_folder["path"] = str(METADATA_OUTPUT)
            output_folder = selected_output_folder["path"]

        cancel_event.clear()
        progress_bar.set(0)
        set_buttons(True)
        results.configure(text="Starting metadata scan...")

        def worker():
            try:
                rows, cancelled = scan_media_files(
                    folder_path,
                    cancel_event,
                    update_progress,
                )

                report_path = None
                if rows and not cancelled:
                    report_path = write_metadata_report(rows, output_folder)

                finish_scan(rows, cancelled, report_path)

            except Exception as error:
                def show_error():
                    set_buttons(False)
                    results.configure(
                        text=(
                            "Metadata scan failed.\n\n"
                            f"Error: {error}"
                        )
                    )

                parent.after(0, show_error)

        scan_thread["thread"] = threading.Thread(target=worker, daemon=True)
        scan_thread["thread"].start()

    def cancel_scan():
        cancel_event.set()
        cancel_button.configure(state="disabled")
        results.configure(text="Cancelling metadata scan now...")

    def open_reports_folder():
        folder_path = selected_output_folder["path"] or str(METADATA_OUTPUT)
        open_folder(folder_path)

    choose_button = ctk.CTkButton(
        button_row,
        text="Choose Folder",
        command=choose_folder,
        width=180,
        height=42,
    )
    choose_button.grid(row=0, column=0, padx=8, pady=8)

    output_button = ctk.CTkButton(
        button_row,
        text="Choose Output",
        command=choose_output_folder,
        width=180,
        height=42,
    )
    output_button.grid(row=0, column=1, padx=8, pady=8)

    scan_button = ctk.CTkButton(
        button_row,
        text="Scan Metadata",
        command=scan_metadata,
        width=180,
        height=42,
    )
    scan_button.grid(row=0, column=2, padx=8, pady=8)

    cancel_button = ctk.CTkButton(
        button_row,
        text="Cancel",
        command=cancel_scan,
        width=180,
        height=42,
        state="disabled",
    )
    cancel_button.grid(row=0, column=3, padx=8, pady=8)

    open_button = ctk.CTkButton(
        output_row,
        text="Open Metadata Reports",
        command=open_reports_folder,
        width=240,
        height=42,
    )
    open_button.grid(row=0, column=0, padx=8, pady=8)

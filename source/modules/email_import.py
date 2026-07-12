import os
import shutil
import threading
import zipfile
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
LAST_ZIP_FOLDER = {"path": str(Path.home() / "Downloads")}


@dataclass
class ZipScanResult:
    total: int = 0
    photos: int = 0
    videos: int = 0
    other: int = 0

    @property
    def media(self):
        return self.photos + self.videos


@dataclass
class ExtractionResult:
    extracted: int = 0
    skipped: int = 0
    renamed_duplicates: int = 0
    cancelled: bool = False


def get_output_folder():
    configured = get_setting("output_folder", str(DEFAULT_OUTPUT_FOLDER))
    configured_path = Path(str(configured)).expanduser()

    try:
        return configured_path.resolve()
    except OSError:
        return configured_path


def get_photo_output_folder():
    return get_output_folder() / "Photos"


def get_video_output_folder():
    return get_output_folder() / "Videos"


def ensure_output_folders():
    get_photo_output_folder().mkdir(parents=True, exist_ok=True)
    get_video_output_folder().mkdir(parents=True, exist_ok=True)


def open_output_folder():
    ensure_output_folders()
    os.startfile(str(get_output_folder()))


def is_photo(filename):
    return Path(filename).suffix.lower() in PHOTO_EXTENSIONS


def is_video(filename):
    return Path(filename).suffix.lower() in VIDEO_EXTENSIONS


def destination_folder_for(filename):
    if is_photo(filename):
        return get_photo_output_folder()

    if is_video(filename):
        return get_video_output_folder()

    return None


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


def scan_zip(zip_path):
    result = ZipScanResult()

    with zipfile.ZipFile(zip_path, "r") as archive:
        for item in archive.namelist():
            if item.endswith("/"):
                continue

            result.total += 1

            if is_photo(item):
                result.photos += 1
            elif is_video(item):
                result.videos += 1
            else:
                result.other += 1

    return result


def extract_media_from_zip(zip_path, cancel_event, progress_callback):
    ensure_output_folders()
    result = ExtractionResult()

    with zipfile.ZipFile(zip_path, "r") as archive:
        files = [item for item in archive.namelist() if not item.endswith("/")]
        total_files = len(files)

        for index, item in enumerate(files, start=1):
            if cancel_event.is_set():
                result.cancelled = True
                break

            filename = os.path.basename(item)
            folder = destination_folder_for(item)

            if not filename or folder is None:
                result.skipped += 1
                progress_callback(index, total_files, result)
                continue

            destination, renamed = unique_destination_path(folder, filename)

            if renamed:
                result.renamed_duplicates += 1

            with archive.open(item) as source, open(destination, "wb") as target:
                shutil.copyfileobj(source, target)

            result.extracted += 1
            progress_callback(index, total_files, result)

    return result


def show_email_import_screen(parent):
    for widget in parent.winfo_children():
        widget.destroy()

    selected_zip = {"path": None}
    scan_result = {"value": None}
    cancel_event = threading.Event()
    worker_thread = {"value": None}

    title = ctk.CTkLabel(
        parent,
        text="Email Photo Import",
        font=("Segoe UI", 28, "bold"),
    )
    title.pack(pady=(25, 10))

    instructions = ctk.CTkLabel(
        parent,
        text=(
            "Choose a ZIP exported from Thunderbird, then extract photos and videos.\n"
            "The saved Settings output folder is used automatically."
        ),
        font=("Segoe UI", 16),
        justify="center",
        wraplength=700,
    )
    instructions.pack(pady=(0, 10))

    results = ctk.CTkLabel(
        parent,
        text=(
            "No ZIP selected yet.\n\n"
            f"Current output folder:\n{get_output_folder()}"
        ),
        justify="left",
        font=("Segoe UI", 15),
        wraplength=720,
    )
    results.pack(pady=15)

    progress_bar = ctk.CTkProgressBar(parent, width=500)
    progress_bar.set(0)
    progress_bar.pack(pady=(5, 10))

    button_row = ctk.CTkFrame(parent, fg_color="transparent")
    button_row.pack(pady=10)

    def set_buttons(is_extracting):
        choose_button.configure(state="disabled" if is_extracting else "normal")
        extract_button.configure(state="disabled" if is_extracting else "normal")
        open_button.configure(state="disabled" if is_extracting else "normal")
        cancel_button.configure(state="normal" if is_extracting else "disabled")

    def safe_configure(widget, **kwargs):
        parent.after(0, lambda: widget.configure(**kwargs))

    def choose_zip():
        zip_path = filedialog.askopenfilename(
            initialdir=LAST_ZIP_FOLDER["path"],
            title="Choose Thunderbird ZIP Export",
            filetypes=[("ZIP files", "*.zip")],
        )

        if not zip_path:
            return

        LAST_ZIP_FOLDER["path"] = str(Path(zip_path).parent)
        selected_zip["path"] = zip_path
        progress_bar.set(0)

        try:
            found = scan_zip(zip_path)
            scan_result["value"] = found
        except zipfile.BadZipFile:
            selected_zip["path"] = None
            scan_result["value"] = None
            results.configure(
                text="That file is not a valid ZIP file. Please choose a different ZIP."
            )
            return
        except Exception as error:
            selected_zip["path"] = None
            scan_result["value"] = None
            results.configure(
                text=f"Could not scan the ZIP file.\n\nError: {error}"
            )
            return

        results.configure(
            text=(
                f"ZIP: {Path(zip_path).name}\n\n"
                f"Photos found: {found.photos}\n"
                f"Videos found: {found.videos}\n"
                f"Other files: {found.other}\n\n"
                f"Total files: {found.total}\n\n"
                f"Output folder:\n{get_output_folder()}\n\n"
                "Ready to extract photos and videos."
            )
        )

    def update_progress(current, total, extraction_result):
        percent = current / total if total else 0

        def apply_update():
            progress_bar.set(percent)
            results.configure(
                text=(
                    "Extracting...\n\n"
                    f"Files checked: {current} of {total}\n"
                    f"Media files extracted: {extraction_result.extracted}\n"
                    f"Non-media files skipped: {extraction_result.skipped}\n"
                    f"Duplicate names renamed: "
                    f"{extraction_result.renamed_duplicates}"
                )
            )

        parent.after(0, apply_update)

    def finish_extraction(extraction_result):
        def apply_finish():
            set_buttons(False)

            if extraction_result.cancelled:
                results.configure(
                    text=(
                        "Extraction cancelled.\n\n"
                        f"Media files extracted before cancel: "
                        f"{extraction_result.extracted}\n"
                        f"Non-media files skipped: {extraction_result.skipped}\n"
                        f"Duplicate names renamed: "
                        f"{extraction_result.renamed_duplicates}\n\n"
                        f"Output folder:\n{get_output_folder()}"
                    )
                )
                return

            progress_bar.set(1)
            results.configure(
                text=(
                    "✔ Extraction Complete\n\n"
                    f"Media files extracted: {extraction_result.extracted}\n"
                    f"Non-media files skipped: {extraction_result.skipped}\n"
                    f"Duplicate names renamed: "
                    f"{extraction_result.renamed_duplicates}\n\n"
                    f"Output folder:\n{get_output_folder()}\n\n"
                    "Use the Open Output Folder button when you want to view the files."
                )
            )

        parent.after(0, apply_finish)

    def extract_media():
        zip_path = selected_zip["path"]

        if not zip_path:
            results.configure(text="Please choose a ZIP file first.")
            return

        if scan_result["value"] and scan_result["value"].media == 0:
            results.configure(text="No photos or videos were found in this ZIP.")
            return

        cancel_event.clear()
        progress_bar.set(0)
        set_buttons(True)
        results.configure(text="Starting extraction...")

        def worker():
            try:
                extraction_result = extract_media_from_zip(
                    zip_path,
                    cancel_event,
                    update_progress,
                )
            except zipfile.BadZipFile:
                parent.after(
                    0,
                    lambda: results.configure(
                        text="That file is no longer a valid ZIP file."
                    ),
                )
                parent.after(0, lambda: set_buttons(False))
                return
            except Exception as error:
                parent.after(
                    0,
                    lambda: results.configure(
                        text=f"Extraction failed.\n\nError: {error}"
                    ),
                )
                parent.after(0, lambda: set_buttons(False))
                return

            finish_extraction(extraction_result)

        worker_thread["value"] = threading.Thread(target=worker, daemon=True)
        worker_thread["value"].start()

    def cancel_extraction():
        cancel_event.set()
        safe_configure(cancel_button, state="disabled")
        safe_configure(
            results,
            text="Cancelling after the current file finishes...",
        )

    choose_button = ctk.CTkButton(
        button_row,
        text="Choose ZIP File",
        command=choose_zip,
        width=180,
        height=42,
    )
    choose_button.grid(row=0, column=0, padx=8, pady=8)

    extract_button = ctk.CTkButton(
        button_row,
        text="Extract Photos/Videos",
        command=extract_media,
        width=180,
        height=42,
    )
    extract_button.grid(row=0, column=1, padx=8, pady=8)

    cancel_button = ctk.CTkButton(
        button_row,
        text="Cancel",
        command=cancel_extraction,
        width=180,
        height=42,
        state="disabled",
    )
    cancel_button.grid(row=0, column=2, padx=8, pady=8)

    open_button = ctk.CTkButton(
        parent,
        text="Open Output Folder",
        command=open_output_folder,
        width=220,
        height=42,
    )
    open_button.pack(pady=(10, 0))

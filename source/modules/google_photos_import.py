import json
import os
import shutil
import subprocess
import threading
from datetime import datetime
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
SIDECAR_EXTENSIONS = {".json"}

DEFAULT_OUTPUT_FOLDER = Path(
    r"C:\Archive\Projects\Digital Archive Toolkit\output"
)
UNSORTED_ALBUM_NAME = "Unsorted"
LAST_TAKEOUT_FOLDER = {"path": str(Path.home() / "Downloads")}


def get_output_folder():
    configured = get_setting("output_folder", str(DEFAULT_OUTPUT_FOLDER))
    configured_path = Path(str(configured)).expanduser()

    try:
        return configured_path.resolve()
    except OSError:
        return configured_path


def get_google_photos_output_folder():
    return get_output_folder() / "Google Photos"


@dataclass
class GoogleTakeoutScanResult:
    total_files: int = 0
    photos: int = 0
    videos: int = 0
    sidecars: int = 0
    other: int = 0
    albums: int = 0

    @property
    def media(self):
        return self.photos + self.videos


@dataclass
class GoogleExtractionResult:
    extracted: int = 0
    skipped: int = 0
    renamed_duplicates: int = 0
    restored_dates: int = 0
    sidecars_matched: int = 0
    cancelled: bool = False


def ensure_output_folder():
    get_google_photos_output_folder().mkdir(parents=True, exist_ok=True)


def open_output_folder():
    output_path = get_google_photos_output_folder()
    output_path.mkdir(parents=True, exist_ok=True)
    os.startfile(str(output_path))


def is_photo(filename):
    return Path(filename).suffix.lower() in PHOTO_EXTENSIONS


def is_video(filename):
    return Path(filename).suffix.lower() in VIDEO_EXTENSIONS


def is_sidecar(filename):
    return Path(filename).suffix.lower() in SIDECAR_EXTENSIONS


def is_media(filename):
    return is_photo(filename) or is_video(filename)


def safe_folder_name(name):
    cleaned = "".join("_" if char in '<>:"/\\|?*' else char for char in name).strip()
    return cleaned or UNSORTED_ALBUM_NAME


def album_name_from_zip_item(item):
    parts = Path(item).parts

    # Google Takeout commonly stores files under:
    # Takeout/Google Photos/Album Name/file.jpg
    if "Google Photos" in parts:
        index = parts.index("Google Photos")
        if len(parts) > index + 2:
            return parts[index + 1]

    return None


def output_folder_for_zip_item(item):
    album_name = album_name_from_zip_item(item)

    if not album_name:
        album_name = UNSORTED_ALBUM_NAME

    return get_google_photos_output_folder() / safe_folder_name(album_name)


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



def sidecar_candidates_for_media(item):
    path = Path(item)
    parent = path.parent
    filename = path.name

    return [
        str(parent / f"{filename}.json"),
        str(parent / f"{path.stem}.json"),
    ]


def read_json_sidecar(archive, sidecar_item):
    try:
        with archive.open(sidecar_item) as sidecar_file:
            return json.load(sidecar_file)
    except (KeyError, json.JSONDecodeError, UnicodeDecodeError, OSError):
        return None


def build_sidecar_index(archive):
    index = {}
    archive_names = set(archive.namelist())

    for item in archive_names:
        if item.endswith("/") or not is_sidecar(item):
            continue

        data = read_json_sidecar(archive, item)
        if not isinstance(data, dict):
            continue

        title = str(data.get("title", "")).strip()
        parent = str(Path(item).parent)

        if title:
            index[(parent.lower(), title.lower())] = (item, data)

        sidecar_name = Path(item).name
        if sidecar_name.lower().endswith(".json"):
            media_name = sidecar_name[:-5]
            index[(parent.lower(), media_name.lower())] = (item, data)

    return index


def find_sidecar_for_media(archive, sidecar_index, item):
    archive_names = set(archive.namelist())

    for candidate in sidecar_candidates_for_media(item):
        if candidate in archive_names:
            data = read_json_sidecar(archive, candidate)
            if isinstance(data, dict):
                return candidate, data

    parent = str(Path(item).parent).lower()
    filename = Path(item).name.lower()
    return sidecar_index.get((parent, filename), (None, None))


def timestamp_from_sidecar(data):
    if not isinstance(data, dict):
        return None

    for section_name in ("photoTakenTime", "creationTime"):
        section = data.get(section_name)

        if isinstance(section, dict):
            timestamp = section.get("timestamp")

            if timestamp not in (None, ""):
                try:
                    return int(timestamp)
                except (TypeError, ValueError):
                    pass

            formatted = section.get("formatted")
            if formatted:
                for date_format in (
                    "%b %d, %Y, %I:%M:%S %p %Z",
                    "%b %d, %Y, %I:%M:%S %p",
                ):
                    try:
                        return int(datetime.strptime(formatted, date_format).timestamp())
                    except ValueError:
                        continue

    return None


def apply_sidecar_timestamp(file_path, sidecar_data):
    timestamp = timestamp_from_sidecar(sidecar_data)

    if timestamp is None:
        return False

    try:
        os.utime(file_path, (timestamp, timestamp))
        return True
    except (OSError, OverflowError, ValueError):
        return False

def scan_google_takeout_zip(zip_path):
    result = GoogleTakeoutScanResult()
    album_names = set()

    with zipfile.ZipFile(zip_path, "r") as archive:
        for item in archive.namelist():
            if item.endswith("/"):
                continue

            result.total_files += 1
            album_name = album_name_from_zip_item(item)

            if album_name:
                album_names.add(album_name)

            if is_photo(item):
                result.photos += 1
            elif is_video(item):
                result.videos += 1
            elif is_sidecar(item):
                result.sidecars += 1
            else:
                result.other += 1

    result.albums = len(album_names)
    return result


def extract_google_takeout_media(zip_path, cancel_event, progress_callback):
    ensure_output_folder()
    result = GoogleExtractionResult()

    with zipfile.ZipFile(zip_path, "r") as archive:
        files = [item for item in archive.namelist() if not item.endswith("/")]
        sidecar_index = build_sidecar_index(archive)
        total_files = len(files)

        for index, item in enumerate(files, start=1):
            if cancel_event.is_set():
                result.cancelled = True
                break

            filename = os.path.basename(item)

            if not filename or not is_media(item):
                result.skipped += 1
                progress_callback(index, total_files, result)
                continue

            folder = output_folder_for_zip_item(item)
            folder.mkdir(parents=True, exist_ok=True)

            destination, renamed = unique_destination_path(folder, filename)

            if renamed:
                result.renamed_duplicates += 1

            with archive.open(item) as source, open(destination, "wb") as target:
                shutil.copyfileobj(source, target)

            _, sidecar_data = find_sidecar_for_media(
                archive,
                sidecar_index,
                item,
            )

            if sidecar_data is not None:
                result.sidecars_matched += 1

                if apply_sidecar_timestamp(destination, sidecar_data):
                    result.restored_dates += 1

            result.extracted += 1
            progress_callback(index, total_files, result)

    return result


def show_google_photos_screen(parent):
    for widget in parent.winfo_children():
        widget.destroy()

    selected_zip = {"path": None}
    scan_result = {"value": None}
    cancel_event = threading.Event()
    worker_thread = {"value": None}

    title = ctk.CTkLabel(
        parent,
        text="Google Photos Import",
        font=("Segoe UI", 28, "bold"),
    )
    title.pack(pady=(25, 10))

    instructions = ctk.CTkLabel(
        parent,
        text=(
            "Choose a Google Takeout ZIP from Google Photos.\n"
            "This uses your saved output folder, preserves albums, and restores dates from Google JSON sidecars."
        ),
        font=("Segoe UI", 16),
        justify="center",
        wraplength=700,
    )
    instructions.pack(pady=(0, 10))

    results = ctk.CTkLabel(
        parent,
        text=(
            "No Google Takeout ZIP selected yet.\n\n"
            f"Current output folder:\n{get_google_photos_output_folder()}"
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

    def set_buttons(is_importing):
        choose_button.configure(state="disabled" if is_importing else "normal")
        import_button.configure(state="disabled" if is_importing else "normal")
        open_button.configure(state="disabled" if is_importing else "normal")
        cancel_button.configure(state="normal" if is_importing else "disabled")

    def safe_configure(widget, **kwargs):
        parent.after(0, lambda: widget.configure(**kwargs))

    def choose_takeout_zip():
        zip_path = filedialog.askopenfilename(
            initialdir=LAST_TAKEOUT_FOLDER["path"],
            title="Choose Google Takeout ZIP",
            filetypes=[("ZIP files", "*.zip")],
        )

        if not zip_path:
            return

        LAST_TAKEOUT_FOLDER["path"] = str(Path(zip_path).parent)
        selected_zip["path"] = zip_path
        progress_bar.set(0)

        try:
            found = scan_google_takeout_zip(zip_path)
            scan_result["value"] = found
        except zipfile.BadZipFile:
            selected_zip["path"] = None
            scan_result["value"] = None
            results.configure(text="That file is not a valid ZIP file. Please choose a different ZIP.")
            return
        except Exception as error:
            selected_zip["path"] = None
            scan_result["value"] = None
            results.configure(text=f"Could not scan the Google Takeout ZIP.\n\nError: {error}")
            return

        results.configure(
            text=(
                f"ZIP: {Path(zip_path).name}\n\n"
                f"Photos found: {found.photos}\n"
                f"Videos found: {found.videos}\n"
                f"Metadata JSON sidecar files: {found.sidecars}\n"
                f"Other files: {found.other}\n\n"
                f"Album folders found: {found.albums}\n"
                f"Total files: {found.total_files}\n\n"
                "Ready to import photos and videos."
            )
        )

    def update_progress(current, total, extraction_result):
        percent = current / total if total else 0

        def apply_update():
            progress_bar.set(percent)
            results.configure(
                text=(
                    "Importing Google Photos...\n\n"
                    f"Files checked: {current} of {total}\n"
                    f"Media files imported: {extraction_result.extracted}\n"
                    f"JSON sidecars matched: {extraction_result.sidecars_matched}\n"
                    f"Dates restored: {extraction_result.restored_dates}\n"
                    f"Non-media files skipped: {extraction_result.skipped}\n"
                    f"Duplicate names renamed: {extraction_result.renamed_duplicates}"
                )
            )

        parent.after(0, apply_update)

    def finish_import(extraction_result):
        def apply_finish():
            set_buttons(False)

            if extraction_result.cancelled:
                results.configure(
                    text=(
                        "Google Photos import cancelled.\n\n"
                        f"Media files imported before cancel: {extraction_result.extracted}\n"
                        f"JSON sidecars matched: {extraction_result.sidecars_matched}\n"
                        f"Dates restored: {extraction_result.restored_dates}\n"
                        f"Non-media files skipped: {extraction_result.skipped}\n"
                        f"Duplicate names renamed: {extraction_result.renamed_duplicates}\n\n"
                        f"Output folder:\n{get_google_photos_output_folder()}"
                    )
                )
                return

            progress_bar.set(1)
            results.configure(
                text=(
                    "✔ Google Photos Import Complete\n\n"
                    f"Media files imported: {extraction_result.extracted}\n"
                    f"JSON sidecars matched: {extraction_result.sidecars_matched}\n"
                    f"Dates restored: {extraction_result.restored_dates}\n"
                    f"Non-media files skipped: {extraction_result.skipped}\n"
                    f"Duplicate names renamed: {extraction_result.renamed_duplicates}\n\n"
                    f"Output folder:\n{get_google_photos_output_folder()}\n\n"
                    "Use the Open Google Photos Output button when you want to view the files."
                )
            )

        parent.after(0, apply_finish)

    def import_google_photos():
        zip_path = selected_zip["path"]

        if not zip_path:
            results.configure(text="Please choose a Google Takeout ZIP first.")
            return

        if scan_result["value"] and scan_result["value"].media == 0:
            results.configure(text="No photos or videos were found in this Google Takeout ZIP.")
            return

        cancel_event.clear()
        progress_bar.set(0)
        set_buttons(True)
        results.configure(text="Starting Google Photos import...")

        def worker():
            try:
                extraction_result = extract_google_takeout_media(zip_path, cancel_event, update_progress)
            except zipfile.BadZipFile:
                parent.after(0, lambda: results.configure(text="That file is no longer a valid ZIP file."))
                parent.after(0, lambda: set_buttons(False))
                return
            except Exception as error:
                parent.after(0, lambda: results.configure(text=f"Google Photos import failed.\n\nError: {error}"))
                parent.after(0, lambda: set_buttons(False))
                return

            finish_import(extraction_result)

        worker_thread["value"] = threading.Thread(target=worker, daemon=True)
        worker_thread["value"].start()

    def cancel_import():
        cancel_event.set()
        safe_configure(cancel_button, state="disabled")
        safe_configure(results, text="Cancelling after the current file finishes...")

    choose_button = ctk.CTkButton(
        button_row,
        text="Choose Takeout ZIP",
        command=choose_takeout_zip,
        width=210,
        height=42,
    )
    choose_button.grid(row=0, column=0, padx=8, pady=8)

    import_button = ctk.CTkButton(
        button_row,
        text="Import Photos/Videos",
        command=import_google_photos,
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
        text="Open Google Photos Output",
        command=open_output_folder,
        width=240,
        height=42,
    )
    open_button.pack(pady=(10, 0))

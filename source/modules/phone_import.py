import os
import shutil
import subprocess
import threading
from datetime import datetime
from dataclasses import dataclass
from pathlib import Path
from tkinter import filedialog

import customtkinter as ctk

from modules.settings import get_setting

try:
    from PIL import Image, UnidentifiedImageError
except ImportError:
    Image = None
    UnidentifiedImageError = OSError

PHOTO_EXTENSIONS = {
    ".jpg", ".jpeg", ".png", ".gif", ".bmp", ".tif", ".tiff", ".heic", ".webp"
}
VIDEO_EXTENSIONS = {
    ".mp4", ".mov", ".avi", ".mkv", ".m4v", ".wmv", ".3gp"
}

DEFAULT_OUTPUT_FOLDER = Path(
    r"C:\Archive\Projects\Digital Archive Toolkit\output"
)
LAST_PHONE_FOLDER = {"path": str(Path.home())}


def get_output_folder():
    configured = get_setting("output_folder", str(DEFAULT_OUTPUT_FOLDER))
    return Path(configured)


def get_phone_output_folder():
    return get_output_folder() / "Phones"

DEFAULT_IGNORED_FOLDER_NAMES = {
    ".thumbnails",
    "thumbnails",
    "thumbnail",
    "cache",
    ".cache",
    "tmp",
    "temp",
    "logs",
    "obb",
    "__pycache__",
}


def get_ignored_folder_names():
    configured = get_setting("ignored_folders", [])

    names = {
        str(name).strip().lower()
        for name in configured
        if str(name).strip()
    }

    return DEFAULT_IGNORED_FOLDER_NAMES.union(names)

IGNORED_PATH_PARTS = {
    ("android", "data"),
    ("android", "obb"),
}


@dataclass
class PhoneScanResult:
    total_files: int = 0
    photos: int = 0
    videos: int = 0
    other: int = 0
    device_type: str = "Unknown phone or folder"
    ignored_folders: dict = None
    live_photo_pairs: int = 0
    live_photo_pairs: int = 0

    @property
    def media(self):
        return self.photos + self.videos


@dataclass
class PhoneImportResult:
    imported: int = 0
    skipped: int = 0
    renamed_duplicates: int = 0
    cancelled: bool = False
    ignored_folders: dict = None


def ensure_output_folder():
    get_phone_output_folder().mkdir(parents=True, exist_ok=True)


def open_output_folder():
    ensure_output_folder()
    subprocess.Popen(["explorer", str(get_phone_output_folder())])


def is_photo(filename):
    return Path(filename).suffix.lower() in PHOTO_EXTENSIONS


def is_video(filename):
    return Path(filename).suffix.lower() in VIDEO_EXTENSIONS


def is_media(filename):
    return is_photo(filename) or is_video(filename)


def safe_folder_name(name):
    cleaned = "".join("_" if char in '<>:"/\\|?*' else char for char in name).strip()
    return cleaned or "Phone Import"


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



def detect_device_type(folder_path):
    folder = Path(folder_path)

    try:
        child_names = {item.name.lower() for item in folder.iterdir()}
    except (OSError, PermissionError):
        child_names = set()

    path_text = str(folder).lower()
    folder_name = folder.name.lower()

    if "iphone" in path_text or any(
        name.startswith(("100apple", "101apple", "102apple", "103apple"))
        for name in child_names
    ):
        return "Apple iPhone"

    if "dcim" in child_names:
        try:
            dcim_folder = next(
                item for item in folder.iterdir() if item.name.lower() == "dcim"
            )
            dcim_children = {item.name.lower() for item in dcim_folder.iterdir()}
        except (OSError, PermissionError, StopIteration):
            dcim_children = set()

        if any(
            name.startswith(("100apple", "101apple", "102apple", "103apple"))
            for name in dcim_children
        ):
            return "Apple iPhone"

        if "camera" in dcim_children or "screenshots" in dcim_children:
            return "Android phone"

        return "Phone DCIM folder"

    if folder_name in {"dcim", "camera"}:
        if any(
            name.startswith(("100apple", "101apple", "102apple", "103apple"))
            for name in child_names
        ):
            return "Apple iPhone"
        return "Phone camera folder"

    if any(marker in path_text for marker in ("android", "camera", "pictures", "screenshots")):
        return "Android phone"

    return "Unknown phone or folder"


MONTH_NAMES = {
    1: "01 January",
    2: "02 February",
    3: "03 March",
    4: "04 April",
    5: "05 May",
    6: "06 June",
    7: "07 July",
    8: "08 August",
    9: "09 September",
    10: "10 October",
    11: "11 November",
    12: "12 December",
}


def read_photo_capture_date(file_path):
    if Image is None:
        return None

    try:
        with Image.open(file_path) as image:
            exif = image.getexif()
            if not exif:
                return None

            for tag_id in (36867, 36868, 306):
                raw_value = exif.get(tag_id)
                if not raw_value:
                    continue

                value = str(raw_value).strip()
                for date_format in ("%Y:%m:%d %H:%M:%S", "%Y-%m-%d %H:%M:%S"):
                    try:
                        return datetime.strptime(value, date_format)
                    except ValueError:
                        continue
    except (OSError, UnidentifiedImageError, ValueError, TypeError):
        return None

    return None


def read_file_date(file_path):
    if is_photo(file_path.name):
        capture_date = read_photo_capture_date(file_path)
        if capture_date is not None:
            return capture_date

    try:
        timestamp = file_path.stat().st_mtime
        if timestamp <= 0:
            return None
        return datetime.fromtimestamp(timestamp)
    except (OSError, OverflowError, ValueError):
        return None


def dated_destination_folder(import_output, file_path, date_override=None):
    file_date = date_override if date_override is not None else read_file_date(file_path)

    if file_date is None:
        return import_output / "Unknown Date"

    return import_output / str(file_date.year) / MONTH_NAMES[file_date.month]



def ignored_folder_label(folder_path):
    path = Path(folder_path)
    lowered_parts = tuple(part.lower() for part in path.parts)

    for ignored_parts in IGNORED_PATH_PARTS:
        ignored_length = len(ignored_parts)
        if lowered_parts[-ignored_length:] == ignored_parts:
            return "\\".join(ignored_parts)

    return path.name


def format_ignored_folders(ignored_folders):
    if not ignored_folders:
        return "Ignored folders: none found"

    lines = ["Ignored folders:"]
    for folder_name, count in sorted(
        ignored_folders.items(),
        key=lambda item: item[0].lower(),
    ):
        lines.append(f"• {folder_name} ({count})")

    return "\n".join(lines)

def should_ignore_folder(folder_path):
    path = Path(folder_path)
    lowered_parts = tuple(part.lower() for part in path.parts)

    if path.name.lower() in get_ignored_folder_names():
        return True

    for ignored_parts in IGNORED_PATH_PARTS:
        ignored_length = len(ignored_parts)
        if lowered_parts[-ignored_length:] == ignored_parts:
            return True

    return False


def remove_ignored_subfolders(current_root, subfolders, ignored_folders=None):
    kept = []

    for folder_name in subfolders:
        candidate = Path(current_root) / folder_name

        if should_ignore_folder(candidate):
            if ignored_folders is not None:
                label = ignored_folder_label(candidate)
                ignored_folders[label] = ignored_folders.get(label, 0) + 1
            continue

        kept.append(folder_name)

    subfolders[:] = kept


LIVE_PHOTO_IMAGE_EXTENSIONS = {".heic", ".jpg", ".jpeg"}


def live_photo_pair_key(file_path):
    path = Path(file_path)
    return path.parent, path.stem.lower()


def find_live_photo_pairs(file_paths):
    grouped = {}

    for file_path in file_paths:
        path = Path(file_path)
        key = live_photo_pair_key(path)
        entry = grouped.setdefault(key, {"images": [], "videos": []})

        if path.suffix.lower() in LIVE_PHOTO_IMAGE_EXTENSIONS:
            entry["images"].append(path)
        elif path.suffix.lower() == ".mov":
            entry["videos"].append(path)

    pair_dates = {}

    for entry in grouped.values():
        if not entry["images"] or not entry["videos"]:
            continue

        still_image = sorted(entry["images"], key=lambda item: item.name.lower())[0]
        pair_date = read_file_date(still_image)

        for item in entry["images"] + entry["videos"]:
            pair_dates[item] = pair_date

    return pair_dates


def count_live_photo_pairs(file_paths):
    pair_members = find_live_photo_pairs(file_paths)
    return len({live_photo_pair_key(file_path) for file_path in pair_members})

def scan_phone_folder(folder_path):
    result = PhoneScanResult(
        device_type=detect_device_type(folder_path),
        ignored_folders={},
    )
    visible_files = []

    for root, subfolders, files in os.walk(folder_path):
        remove_ignored_subfolders(root, subfolders, result.ignored_folders)

        for filename in files:
            file_path = Path(root) / filename
            visible_files.append(file_path)
            result.total_files += 1

            if is_photo(filename):
                result.photos += 1
            elif is_video(filename):
                result.videos += 1
            else:
                result.other += 1

    result.live_photo_pairs = count_live_photo_pairs(visible_files)
    return result


def import_phone_media(folder_path, cancel_event, progress_callback):
    ensure_output_folder()
    result = PhoneImportResult(ignored_folders={})

    source_root = Path(folder_path)
    import_folder_name = safe_folder_name(source_root.name)
    import_output = get_phone_output_folder() / import_folder_name
    import_output.mkdir(parents=True, exist_ok=True)

    files_to_check = []

    for root, subfolders, files in os.walk(folder_path):
        remove_ignored_subfolders(root, subfolders, result.ignored_folders)

        for filename in files:
            files_to_check.append(Path(root) / filename)

    total_files = len(files_to_check)
    live_photo_pair_dates = find_live_photo_pairs(files_to_check)
    result.live_photo_pairs = len(
        {live_photo_pair_key(file_path) for file_path in live_photo_pair_dates}
    )

    for index, source_path in enumerate(files_to_check, start=1):
        if cancel_event.is_set():
            result.cancelled = True
            break

        if not is_media(source_path.name):
            result.skipped += 1
            progress_callback(index, total_files, result)
            continue

        pair_date = live_photo_pair_dates.get(source_path)
        destination_folder = dated_destination_folder(
            import_output,
            source_path,
            date_override=pair_date,
        )
        destination_folder.mkdir(parents=True, exist_ok=True)

        destination, renamed = unique_destination_path(destination_folder, source_path.name)

        if renamed:
            result.renamed_duplicates += 1

        shutil.copy2(source_path, destination)
        result.imported += 1
        progress_callback(index, total_files, result)

    return result


def show_phone_import_screen(parent):
    for widget in parent.winfo_children():
        widget.destroy()

    selected_folder = {"path": None}
    scan_result = {"value": None}
    cancel_event = threading.Event()
    worker_thread = {"value": None}

    title = ctk.CTkLabel(
        parent,
        text="Phone Import",
        font=("Segoe UI", 28, "bold"),
    )
    title.pack(pady=(25, 10))

    instructions = ctk.CTkLabel(
        parent,
        text=(
            "Choose a phone backup folder, camera folder, or copied DCIM folder.\n"
            "This uses your saved output and ignored-folder settings while keeping Live Photos together."
        ),
        font=("Segoe UI", 16),
        justify="center",
        wraplength=700,
    )
    instructions.pack(pady=(0, 10))

    results = ctk.CTkLabel(
        parent,
        text="No phone folder selected yet.",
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

    def choose_phone_folder():
        folder_path = filedialog.askdirectory(
            initialdir=LAST_PHONE_FOLDER["path"],
            title="Choose Phone Folder",
        )

        if not folder_path:
            return

        LAST_PHONE_FOLDER["path"] = folder_path
        selected_folder["path"] = folder_path
        progress_bar.set(0)

        try:
            found = scan_phone_folder(folder_path)
            scan_result["value"] = found
        except Exception as error:
            selected_folder["path"] = None
            scan_result["value"] = None
            results.configure(text=f"Could not scan the phone folder.\n\nError: {error}")
            return

        results.configure(
            text=(
                f"Folder: {Path(folder_path).name}\n"
                f"Detected source: {found.device_type}\n\n"
                f"Photos found: {found.photos}\n"
                f"Videos found: {found.videos}\n"
                f"Live/Motion Photo pairs: {found.live_photo_pairs}\n"
                f"Other files: {found.other}\n\n"
                f"Total files: {found.total_files}\n\n"
                f"{format_ignored_folders(found.ignored_folders)}\n\n"
                "Ready to import and organize photos and videos by date."
            )
        )

    def update_progress(current, total, import_result):
        percent = current / total if total else 0

        def apply_update():
            progress_bar.set(percent)
            results.configure(
                text=(
                    "Importing phone photos...\n\n"
                    f"Files checked: {current} of {total}\n"
                    f"Media files imported: {import_result.imported}\n"
                    f"Live/Motion Photo pairs: {import_result.live_photo_pairs}\n"
                    f"Live/Motion Photo pairs: {import_result.live_photo_pairs}\n"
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
                        "Phone import cancelled.\n\n"
                        f"Media files imported before cancel: {import_result.imported}\n"
                        f"Live/Motion Photo pairs: {import_result.live_photo_pairs}\n"
                        f"Non-media files skipped: {import_result.skipped}\n"
                        f"Duplicate names renamed: {import_result.renamed_duplicates}\n\n"
                        f"{format_ignored_folders(import_result.ignored_folders)}\n\n"
                        f"Output folder:\n{get_phone_output_folder()}"
                    )
                )
                return

            progress_bar.set(1)
            results.configure(
                text=(
                    "✔ Phone Import Complete\n\n"
                    f"Media files imported: {import_result.imported}\n"
                    f"Non-media files skipped: {import_result.skipped}\n"
                    f"Duplicate names renamed: {import_result.renamed_duplicates}\n\n"
                    f"{format_ignored_folders(import_result.ignored_folders)}\n\n"
                    f"Output folder:\n{get_phone_output_folder()}\n\n"
                    "Files were organized into year and month folders.\n"
                    "Use the Open Phone Output button when you want to view them."
                )
            )

        parent.after(0, apply_finish)

    def import_phone_photos():
        folder_path = selected_folder["path"]

        if not folder_path:
            results.configure(text="Please choose a phone folder first.")
            return

        if scan_result["value"] and scan_result["value"].media == 0:
            results.configure(text="No photos or videos were found in this phone folder.")
            return

        cancel_event.clear()
        progress_bar.set(0)
        set_buttons(True)
        results.configure(text="Starting phone import...")

        def worker():
            try:
                import_result = import_phone_media(folder_path, cancel_event, update_progress)
            except Exception as error:
                parent.after(
                    0,
                    lambda: results.configure(text=f"Phone import failed.\n\nError: {error}")
                )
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
        text="Choose Phone Folder",
        command=choose_phone_folder,
        width=210,
        height=42,
    )
    choose_button.grid(row=0, column=0, padx=8, pady=8)

    import_button = ctk.CTkButton(
        button_row,
        text="Import Photos/Videos",
        command=import_phone_photos,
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
        text="Open Phone Output",
        command=open_output_folder,
        width=240,
        height=42,
    )
    open_button.pack(pady=(10, 0))

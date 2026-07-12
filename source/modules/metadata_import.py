import csv
import os
import subprocess
import threading
from datetime import datetime
from pathlib import Path
from tkinter import filedialog

import customtkinter as ctk

from modules.settings import get_setting

try:
    from PIL import ExifTags, Image, UnidentifiedImageError
except ImportError:
    ExifTags = None
    Image = None
    UnidentifiedImageError = OSError


PHOTO_EXTENSIONS = {
    ".jpg", ".jpeg", ".png", ".gif", ".bmp", ".tif", ".tiff", ".heic", ".webp"
}

VIDEO_EXTENSIONS = {
    ".mp4", ".mov", ".avi", ".mkv", ".m4v", ".wmv", ".3gp"
}

DEFAULT_OUTPUT_FOLDER = Path(r"C:\Archive\Projects\Digital Archive Toolkit\output")

LAST_METADATA_FOLDER = {"path": str(Path.home())}

def get_output_folder():
    configured = get_setting("output_folder", str(DEFAULT_OUTPUT_FOLDER))
    configured_path = Path(str(configured)).expanduser()

    try:
        return configured_path.resolve()
    except OSError:
        return configured_path

def get_metadata_output_folder():
    return get_output_folder() / "Metadata Reports"

LAST_OUTPUT_FOLDER = {"path": None}


def ensure_output_folder(folder_path=None):
    output_path = Path(folder_path) if folder_path else get_metadata_output_folder()
    output_path.mkdir(parents=True, exist_ok=True)
    return output_path


def open_folder(folder_path):
    output_path = ensure_output_folder(folder_path)
    os.startfile(str(output_path))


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



def format_exif_datetime(value):
    if not value:
        return ""

    value = str(value).strip()

    for date_format in (
        "%Y:%m:%d %H:%M:%S",
        "%Y-%m-%d %H:%M:%S",
        "%Y:%m:%d",
        "%Y-%m-%d",
    ):
        try:
            parsed = datetime.strptime(value, date_format)
            return parsed.strftime("%Y-%m-%d %I:%M:%S %p")
        except ValueError:
            continue

    return value


def gps_value_to_float(value):
    try:
        degrees = float(value[0])
        minutes = float(value[1])
        seconds = float(value[2])
        return degrees + (minutes / 60.0) + (seconds / 3600.0)
    except Exception:
        return None


def extract_gps_coordinates(gps_info):
    if not gps_info or ExifTags is None:
        return "", ""

    decoded = {}

    for key, value in gps_info.items():
        tag_name = ExifTags.GPSTAGS.get(key, key)
        decoded[tag_name] = value

    latitude = gps_value_to_float(decoded.get("GPSLatitude"))
    longitude = gps_value_to_float(decoded.get("GPSLongitude"))

    if latitude is None or longitude is None:
        return "", ""

    if str(decoded.get("GPSLatitudeRef", "")).upper() == "S":
        latitude *= -1

    if str(decoded.get("GPSLongitudeRef", "")).upper() == "W":
        longitude *= -1

    return f"{latitude:.6f}", f"{longitude:.6f}"


def read_photo_metadata(file_path):
    metadata = {
        "Capture Date": "",
        "Camera Make": "",
        "Camera Model": "",
        "Width": "",
        "Height": "",
        "Orientation": "",
        "Latitude": "",
        "Longitude": "",
    }

    if Image is None:
        return metadata

    try:
        with Image.open(file_path) as image:
            metadata["Width"] = image.width
            metadata["Height"] = image.height

            exif = image.getexif()
            if not exif:
                return metadata

            decoded = {}

            for tag_id, value in exif.items():
                tag_name = ExifTags.TAGS.get(tag_id, tag_id) if ExifTags else tag_id
                decoded[tag_name] = value

            capture_value = (
                decoded.get("DateTimeOriginal")
                or decoded.get("DateTimeDigitized")
                or decoded.get("DateTime")
            )

            metadata["Capture Date"] = format_exif_datetime(capture_value)
            metadata["Camera Make"] = str(decoded.get("Make", "")).strip()
            metadata["Camera Model"] = str(decoded.get("Model", "")).strip()
            metadata["Orientation"] = str(decoded.get("Orientation", "")).strip()

            latitude, longitude = extract_gps_coordinates(decoded.get("GPSInfo"))
            metadata["Latitude"] = latitude
            metadata["Longitude"] = longitude

    except (OSError, UnidentifiedImageError, ValueError, TypeError):
        pass

    return metadata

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

        photo_metadata = (
            read_photo_metadata(file_path)
            if get_media_type(file_path) == "Photo"
            else {
                "Capture Date": "",
                "Camera Make": "",
                "Camera Model": "",
                "Width": "",
                "Height": "",
                "Orientation": "",
                "Latitude": "",
                "Longitude": "",
            }
        )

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
            "Capture Date": photo_metadata["Capture Date"],
            "Camera Make": photo_metadata["Camera Make"],
            "Camera Model": photo_metadata["Camera Model"],
            "Width": photo_metadata["Width"],
            "Height": photo_metadata["Height"],
            "Orientation": photo_metadata["Orientation"],
            "Latitude": photo_metadata["Latitude"],
            "Longitude": photo_metadata["Longitude"],
        })

        progress_callback(index, total)

    return rows, cancel_event.is_set()



def parse_report_date(value):
    if not value:
        return None

    for date_format in (
        "%Y-%m-%d %I:%M:%S %p",
        "%Y-%m-%d",
    ):
        try:
            return datetime.strptime(str(value), date_format)
        except ValueError:
            continue

    return None


def build_metadata_summary(rows):
    summary = {
        "photo_count": 0,
        "video_count": 0,
        "gps_count": 0,
        "missing_capture_date_count": 0,
        "missing_photo_exif_count": 0,
        "readable_photo_exif_count": 0,
        "earliest_capture_date": "",
        "latest_capture_date": "",
        "camera_models": [],
        "extensions": [],
        "duplicate_filenames": [],
    }

    capture_dates = []
    camera_models = set()
    extensions = set()
    filename_counts = {}

    for row in rows:
        media_type = row.get("Media Type", "")
        extension = row.get("Extension", "")
        filename = row.get("File Name", "")

        if media_type == "Photo":
            summary["photo_count"] += 1

            capture_date = row.get("Capture Date", "")
            parsed_capture_date = parse_report_date(capture_date)

            if parsed_capture_date:
                capture_dates.append(parsed_capture_date)
            else:
                summary["missing_capture_date_count"] += 1

            has_exif = any(
                row.get(field, "")
                for field in (
                    "Capture Date",
                    "Camera Make",
                    "Camera Model",
                    "Orientation",
                    "Latitude",
                    "Longitude",
                )
            )
            if has_exif:
                summary["readable_photo_exif_count"] += 1
            else:
                summary["missing_photo_exif_count"] += 1

            if row.get("Latitude") and row.get("Longitude"):
                summary["gps_count"] += 1

            camera_make = str(row.get("Camera Make", "")).strip()
            camera_model = str(row.get("Camera Model", "")).strip()
            camera_label = " ".join(
                part for part in (camera_make, camera_model) if part
            ).strip()
            if camera_label:
                camera_models.add(camera_label)

        elif media_type == "Video":
            summary["video_count"] += 1

        if extension:
            extensions.add(extension)

        if filename:
            lowered_name = filename.lower()
            filename_counts[lowered_name] = filename_counts.get(lowered_name, 0) + 1

    if capture_dates:
        earliest = min(capture_dates)
        latest = max(capture_dates)
        summary["earliest_capture_date"] = earliest.strftime("%Y-%m-%d")
        summary["latest_capture_date"] = latest.strftime("%Y-%m-%d")

    summary["camera_models"] = sorted(camera_models)
    summary["extensions"] = sorted(extensions)
    summary["duplicate_filenames"] = sorted(
        name for name, count in filename_counts.items() if count > 1
    )

    return summary


def format_summary_text(summary):
    cameras = ", ".join(summary["camera_models"]) or "None found"
    extensions = ", ".join(summary["extensions"]) or "None found"

    if summary["earliest_capture_date"] and summary["latest_capture_date"]:
        date_range = (
            f"{summary['earliest_capture_date']} to "
            f"{summary['latest_capture_date']}"
        )
    else:
        date_range = "No capture dates found"

    return (
        f"Photos: {summary['photo_count']}\n"
        f"Videos: {summary['video_count']}\n"
        f"Capture date range: {date_range}\n"
        f"Photos with readable EXIF: {summary['readable_photo_exif_count']}\n"
        f"Photos without readable EXIF: {summary['missing_photo_exif_count']}\n"
        f"Photos missing capture date: {summary['missing_capture_date_count']}\n"
        f"GPS-tagged photos: {summary['gps_count']}\n"
        f"Duplicate filenames: {len(summary['duplicate_filenames'])}\n"
        f"Camera models: {cameras}\n"
        f"File types: {extensions}"
    )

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
        "Capture Date",
        "Camera Make",
        "Camera Model",
        "Width",
        "Height",
        "Orientation",
        "Latitude",
        "Longitude",
    ]

    with open(report_path, "w", newline="", encoding="utf-8-sig") as csvfile:
        writer = csv.DictWriter(csvfile, fieldnames=fieldnames)
        writer.writeheader()

        for row in rows:
            writer.writerow(row)

        summary = build_metadata_summary(rows)

        writer.writerow({})
        writer.writerow({"File Name": "SUMMARY"})
        writer.writerow({"File Name": "Photos", "Size Readable": summary["photo_count"]})
        writer.writerow({"File Name": "Videos", "Size Readable": summary["video_count"]})
        writer.writerow({
            "File Name": "Earliest Capture Date",
            "Capture Date": summary["earliest_capture_date"],
        })
        writer.writerow({
            "File Name": "Latest Capture Date",
            "Capture Date": summary["latest_capture_date"],
        })
        writer.writerow({
            "File Name": "GPS-tagged Photos",
            "Size Readable": summary["gps_count"],
        })
        writer.writerow({
            "File Name": "Photos With Readable EXIF",
            "Size Readable": summary["readable_photo_exif_count"],
        })
        writer.writerow({
            "File Name": "Photos Without Readable EXIF",
            "Size Readable": summary["missing_photo_exif_count"],
        })
        writer.writerow({
            "File Name": "Photos Missing Capture Date",
            "Size Readable": summary["missing_capture_date_count"],
        })
        writer.writerow({
            "File Name": "Duplicate Filenames",
            "Size Readable": len(summary["duplicate_filenames"]),
        })
        writer.writerow({
            "File Name": "Camera Models",
            "Camera Model": ", ".join(summary["camera_models"]),
        })
        writer.writerow({
            "File Name": "File Types",
            "Extension": ", ".join(summary["extensions"]),
        })

    return report_path


def show_metadata_import_screen(parent):
    for widget in parent.winfo_children():
        widget.destroy()

    selected_folder = {"path": None}
    selected_output_folder = {"path": None}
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
            "Choose a folder to scan photo and video metadata.\n"
            "The saved Settings output folder is used automatically unless you choose a different one here."
        ),
        font=("Segoe UI", 16),
        justify="center",
        wraplength=760,
    )
    instructions.pack(pady=(0, 10))

    results = ctk.CTkLabel(
        parent,
        text=(
            "No folder selected yet.\n\n"
            f"Current metadata reports folder:\n{get_metadata_output_folder()}"
        ),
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
        output_text = selected_output_folder["path"] or str(get_metadata_output_folder())

        results.configure(
            text=(
                f"Folder to scan:\n{folder_text}\n\n"
                f"CSV output folder:\n{output_text}\n\n"
                "Ready to scan file details and photo EXIF metadata."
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
        initial_output = (
            LAST_OUTPUT_FOLDER["path"]
            or str(get_metadata_output_folder())
        )

        folder_path = filedialog.askdirectory(
            initialdir=initial_output,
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

            summary = build_metadata_summary(rows)

            results.configure(
                text=(
                    "✔ Metadata Scan Complete\n\n"
                    f"Media files found: {len(rows)}\n"
                    f"Total media size: {format_bytes(total_size)}\n\n"
                    f"{format_summary_text(summary)}\n\n"
                    f"CSV report:\n{report_text}\n\n"
                    "No files were changed."
                )
            )

        parent.after(0, apply_finish)

    def scan_metadata():
        folder_path = selected_folder["path"]
        output_folder = (
            selected_output_folder["path"]
            or str(get_metadata_output_folder())
        )

        if not folder_path:
            results.configure(text="Please choose a folder first.")
            return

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
        folder_path = (
            selected_output_folder["path"]
            or str(get_metadata_output_folder())
        )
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

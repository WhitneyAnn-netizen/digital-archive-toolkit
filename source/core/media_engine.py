import os
import shutil
import subprocess
import zipfile
from dataclasses import dataclass
from pathlib import Path

PHOTO_EXTENSIONS = {
    ".jpg", ".jpeg", ".png", ".gif", ".bmp", ".tif", ".tiff", ".heic", ".webp"
}
VIDEO_EXTENSIONS = {
    ".mp4", ".mov", ".avi", ".mkv", ".m4v", ".wmv", ".3gp"
}
SIDECAR_EXTENSIONS = {".json"}


@dataclass
class MediaScanResult:
    total_files: int = 0
    photos: int = 0
    videos: int = 0
    sidecars: int = 0
    other: int = 0
    media_size_bytes: int = 0
    cancelled: bool = False

    @property
    def media(self):
        return self.photos + self.videos


@dataclass
class MediaExtractionResult:
    extracted: int = 0
    skipped: int = 0
    renamed_duplicates: int = 0
    cancelled: bool = False


@dataclass
class ZipScanResult:
    total_files: int = 0
    photos: int = 0
    videos: int = 0
    sidecars: int = 0
    other: int = 0
    albums: int = 0

    @property
    def media(self):
        return self.photos + self.videos


def is_photo(filename):
    return Path(filename).suffix.lower() in PHOTO_EXTENSIONS


def is_video(filename):
    return Path(filename).suffix.lower() in VIDEO_EXTENSIONS


def is_sidecar(filename):
    return Path(filename).suffix.lower() in SIDECAR_EXTENSIONS


def is_media(filename):
    return is_photo(filename) or is_video(filename)


def format_file_size(size_bytes):
    if size_bytes <= 0:
        return "0 B"

    units = ["B", "KB", "MB", "GB", "TB"]
    size = float(size_bytes)

    for unit in units:
        if size < 1024 or unit == units[-1]:
            if unit == "B":
                return f"{int(size)} {unit}"
            return f"{size:.2f} {unit}"
        size /= 1024

    return f"{size_bytes} B"


def open_folder(folder_path):
    path = Path(folder_path)
    if path.exists():
        subprocess.Popen(["explorer", str(path)])


def ensure_folder(folder_path):
    Path(folder_path).mkdir(parents=True, exist_ok=True)


def unique_destination_path(folder, filename):
    folder = Path(folder)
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


def count_folder_files(folder_path, cancel_event=None):
    count = 0

    for root, dirs, files in os.walk(folder_path):
        if cancel_event and cancel_event.is_set():
            break
        count += len(files)

    return count


def scan_folder_for_media(folder_path, cancel_event, progress_callback=None):
    result = MediaScanResult()
    total_to_check = count_folder_files(folder_path, cancel_event)

    if cancel_event and cancel_event.is_set():
        result.cancelled = True
        return result

    checked = 0

    for root, dirs, files in os.walk(folder_path):
        if cancel_event and cancel_event.is_set():
            result.cancelled = True
            break

        for filename in files:
            if cancel_event and cancel_event.is_set():
                result.cancelled = True
                break

            checked += 1
            result.total_files += 1
            file_path = Path(root) / filename

            if is_photo(filename):
                result.photos += 1
                try:
                    result.media_size_bytes += file_path.stat().st_size
                except OSError:
                    pass
            elif is_video(filename):
                result.videos += 1
                try:
                    result.media_size_bytes += file_path.stat().st_size
                except OSError:
                    pass
            elif is_sidecar(filename):
                result.sidecars += 1
            else:
                result.other += 1

            if progress_callback:
                progress_callback(checked, total_to_check, result)

    return result


def scan_zip_for_media(zip_path, album_detector=None):
    result = ZipScanResult()
    album_names = set()

    with zipfile.ZipFile(zip_path, "r") as archive:
        for item in archive.namelist():
            if item.endswith("/"):
                continue

            result.total_files += 1

            if album_detector:
                album_name = album_detector(item)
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


def extract_folder_media(source_folder, destination_folder, cancel_event, progress_callback=None, preserve_folders=True):
    result = MediaExtractionResult()
    source_folder = Path(source_folder)
    destination_folder = Path(destination_folder)
    ensure_folder(destination_folder)

    all_files = []
    for root, dirs, files in os.walk(source_folder):
        if cancel_event and cancel_event.is_set():
            result.cancelled = True
            return result
        for filename in files:
            all_files.append(Path(root) / filename)

    total_files = len(all_files)

    for index, file_path in enumerate(all_files, start=1):
        if cancel_event and cancel_event.is_set():
            result.cancelled = True
            break

        if not is_media(file_path.name):
            result.skipped += 1
            if progress_callback:
                progress_callback(index, total_files, result)
            continue

        if preserve_folders:
            try:
                relative_parent = file_path.parent.relative_to(source_folder)
            except ValueError:
                relative_parent = Path()
            target_folder = destination_folder / relative_parent
        else:
            target_folder = destination_folder

        ensure_folder(target_folder)
        destination, renamed = unique_destination_path(target_folder, file_path.name)

        if renamed:
            result.renamed_duplicates += 1

        shutil.copy2(file_path, destination)
        result.extracted += 1

        if progress_callback:
            progress_callback(index, total_files, result)

    return result


def extract_zip_media(zip_path, destination_folder, cancel_event, progress_callback=None, destination_mapper=None):
    result = MediaExtractionResult()
    destination_folder = Path(destination_folder)
    ensure_folder(destination_folder)

    with zipfile.ZipFile(zip_path, "r") as archive:
        files = [item for item in archive.namelist() if not item.endswith("/")]
        total_files = len(files)

        for index, item in enumerate(files, start=1):
            if cancel_event and cancel_event.is_set():
                result.cancelled = True
                break

            filename = os.path.basename(item)

            if not filename or not is_media(filename):
                result.skipped += 1
                if progress_callback:
                    progress_callback(index, total_files, result)
                continue

            if destination_mapper:
                target_folder = Path(destination_mapper(item, destination_folder))
            else:
                target_folder = destination_folder

            ensure_folder(target_folder)
            destination, renamed = unique_destination_path(target_folder, filename)

            if renamed:
                result.renamed_duplicates += 1

            with archive.open(item) as source, open(destination, "wb") as target:
                shutil.copyfileobj(source, target)

            result.extracted += 1

            if progress_callback:
                progress_callback(index, total_files, result)

    return result

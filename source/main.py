import customtkinter as ctk

from modules.email_import import show_email_import_screen
from modules.google_photos_import import show_google_photos_screen
from modules.phone_import import show_phone_import_screen
from modules.external_drive_import import show_external_drive_screen
from modules.duplicate_finder import show_duplicate_finder_screen
from modules.metadata_import import show_metadata_import_screen
from modules.settings import show_settings_screen

APP_TITLE = "Digital Archive Toolkit"
APP_VERSION = "Version 2.3"
WINDOW_SIZE = "1000x650"

ctk.set_appearance_mode("dark")
ctk.set_default_color_theme("blue")


class DigitalArchiveToolkit(ctk.CTk):
    def __init__(self):
        super().__init__()

        self.title(f"{APP_TITLE} - {APP_VERSION}")
        self.geometry(WINDOW_SIZE)
        self.minsize(900, 600)

        self.sidebar = ctk.CTkFrame(self, width=220)
        self.sidebar.pack(side="left", fill="y")
        self.sidebar.pack_propagate(False)

        self.main = ctk.CTkFrame(self)
        self.main.pack(side="right", expand=True, fill="both", padx=20, pady=20)

        self.pages = [
            ("📧 Email Photos", lambda: show_email_import_screen(self.main), True),
            ("☁️ Google Photos", lambda: show_google_photos_screen(self.main), True),
            ("📱 Phones", lambda: show_phone_import_screen(self.main), True),
            ("💾 External Drives", lambda: show_external_drive_screen(self.main), True),
            ("🧹 Duplicates", lambda: show_duplicate_finder_screen(self.main), True),
            ("🏷️ Metadata", lambda: show_metadata_import_screen(self.main), True),
            ("⚙️ Settings", lambda: show_settings_screen(self.main), True),
        ]

        self.build_sidebar()
        self.show_welcome()

    def clear_main(self):
        for w in self.main.winfo_children():
            w.destroy()

    def build_sidebar(self):
        ctk.CTkLabel(
            self.sidebar,
            text="Digital\nArchive\nToolkit",
            font=("Segoe UI",24,"bold"),
            justify="center"
        ).pack(pady=(30,20))

        for text, cmd, enabled in self.pages:
            ctk.CTkButton(
                self.sidebar,
                text=text,
                command=cmd if enabled else None,
                state="normal" if enabled else "disabled"
            ).pack(fill="x", padx=15, pady=8)

        ctk.CTkLabel(
            self.sidebar,
            text=APP_VERSION,
            font=("Segoe UI",12),
            text_color="gray70"
        ).pack(side="bottom", pady=20)

    def show_welcome(self):
        self.clear_main()
        ctk.CTkLabel(
            self.main,
            text="Welcome",
            font=("Segoe UI",30,"bold")
        ).pack(pady=(30,10))

        ctk.CTkLabel(
            self.main,
            text="Choose a tool from the menu on the left.",
            font=("Segoe UI",16)
        ).pack()

if __name__ == "__main__":
    app = DigitalArchiveToolkit()
    app.mainloop()

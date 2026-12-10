"""Modern Desktop GUI for Naukri Job Search & Application Assistant."""

from __future__ import annotations

import logging
import queue
import random
import sys
import threading
import tkinter as tk
import webbrowser
from datetime import datetime
from pathlib import Path
from tkinter import filedialog, messagebox, ttk
from typing import Any, Callable

import customtkinter as ctk
from PIL import Image

import config
from core.applier import BLOCKED_RUN_MESSAGE, BLOCKED_STREAK_LIMIT, safe_apply_to_job
from core.browser import (
    ProfileInUseError,
    SessionExpiredError,
    SiteBlockedError,
    launch_login_browser,
    open_browser,
    verify_session,
)
from core.job_export import STATUS_LABELS, export_jobs_csv, match_percent, status_label
from core.job_scraper import collect_jobs
import html
from core.notifier import _send_email, build_skipped_external_sections, create_file_handler, send_summary_notification
from core.profile_refresher import refresh_profile
from core.questionnaire import QuestionnaireSolver, build_candidate_context, extract_profile_and_keywords_from_resume, extract_resume_text
from core.tracker import JobTracker

ctk.set_appearance_mode("dark")
ctk.set_default_color_theme("blue")

ALL_DATES = "All dates"
ALL_STATUSES = "All statuses"


def _resource_path(relative: str) -> Path:
    """Resolve bundled asset paths both in dev mode and inside PyInstaller .exe."""
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))
    candidate = base / relative
    if candidate.exists():
        return candidate
    return Path(__file__).resolve().parent / relative


class SettingsError(ValueError):
    """A setting on screen is not valid; the message is shown to the user."""


class QueueLogHandler(logging.Handler):
    """Forwards log records into a thread-safe queue for the GUI log viewer."""

    def __init__(self, log_queue: queue.Queue[str]) -> None:
        super().__init__()
        self.log_queue = log_queue

    def emit(self, record: logging.LogRecord) -> None:
        try:
            msg = self.format(record)
            self.log_queue.put(msg)
        except Exception:
            pass


class SetupWizardModal(ctk.CTkToplevel):
    """3-step first-time onboarding wizard for new users."""

    def __init__(self, parent: "NaukriAssistantApp") -> None:
        super().__init__(parent)
        self.parent_app = parent
        self.title("Welcome — Naukri Job Assistant Setup")
        self.geometry("620x470")
        self.resizable(False, False)
        self.transient(parent)
        self.grab_set()
        self.protocol("WM_DELETE_WINDOW", self._finish)

        ico_path = _resource_path("assets/app_icon.ico")
        if ico_path.exists():
            try:
                self.after(200, lambda: self.iconbitmap(str(ico_path)))
            except Exception:
                pass

        self.step = 0
        self.wiz_api_key = ctk.StringVar(value=parent.gemini_key_var.get())
        self.wiz_resume = ctk.StringVar(value=parent.resume_path_var.get())
        self.wiz_status = ctk.StringVar(value="")

        # Header
        header = ctk.CTkFrame(self, fg_color="#0F172A", corner_radius=0, height=74)
        header.pack(fill="x")
        header.pack_propagate(False)
        ctk.CTkLabel(
            header,
            text="Naukri Job Assistant — Quick Setup",
            font=ctk.CTkFont(size=18, weight="bold"),
            text_color="#F8FAFC",
        ).pack(anchor="w", padx=24, pady=(14, 0))
        self.step_subtitle = ctk.CTkLabel(
            header,
            text="Step 1 of 3 — Connect Gemini AI",
            font=ctk.CTkFont(size=12),
            text_color="#38BDF8",
        )
        self.step_subtitle.pack(anchor="w", padx=24, pady=(2, 10))

        # Body container
        self.body = ctk.CTkFrame(self, fg_color="transparent")
        self.body.pack(fill="both", expand=True, padx=24, pady=18)

        # Footer buttons
        footer = ctk.CTkFrame(self, fg_color="transparent")
        footer.pack(fill="x", padx=24, pady=(0, 18))
        self.back_btn = ctk.CTkButton(footer, text="Back", width=90, fg_color="#334155", hover_color="#475569", command=self._prev_step)
        self.back_btn.pack(side="left")

        ctk.CTkButton(
            footer,
            text="Skip Setup",
            width=95,
            fg_color="transparent",
            border_width=1,
            border_color="#475569",
            command=self._finish,
        ).pack(side="left", padx=(10, 0))

        self.next_btn = ctk.CTkButton(footer, text="Next ->", width=130, command=self._next_step)
        self.next_btn.pack(side="right")

        self._render_step()

    def _clear_body(self) -> None:
        for w in self.body.winfo_children():
            w.destroy()

    def _render_step(self) -> None:
        self._clear_body()
        self.wiz_status.set("")

        if self.step == 0:
            self.step_subtitle.configure(text="Step 1 of 3 — Connect Gemini AI (BYOK)")
            self.back_btn.configure(state="disabled")
            self.next_btn.configure(text="Next ->")

            ctk.CTkLabel(
                self.body,
                text="Enter your free Google Gemini API Key so the app can read your resume\nand answer Naukri screening questionnaires automatically.",
                justify="left",
                font=ctk.CTkFont(size=13),
            ).pack(anchor="w", pady=(6, 14))

            ctk.CTkLabel(self.body, text="Gemini API Key:", font=ctk.CTkFont(weight="bold")).pack(anchor="w")
            ctk.CTkEntry(self.body, textvariable=self.wiz_api_key, show="*", height=36, placeholder_text="AIza...").pack(
                fill="x", pady=(6, 12)
            )

            ctk.CTkButton(
                self.body,
                text="Get Free Gemini API Key (Google AI Studio)",
                fg_color="#1E293B",
                hover_color="#334155",
                border_width=1,
                border_color="#38BDF8",
                command=lambda: webbrowser.open("https://aistudio.google.com/apikey"),
            ).pack(anchor="w", pady=(4, 0))

        elif self.step == 1:
            self.step_subtitle.configure(text="Step 2 of 3 — Upload Resume & AI Auto-Fill")
            self.back_btn.configure(state="normal")
            self.next_btn.configure(text="Next ->")

            ctk.CTkLabel(
                self.body,
                text="Select your resume (.pdf, .docx, or .txt). Click Auto-Fill to let Gemini\nextract your job search keywords, skills, and experience automatically.",
                justify="left",
                font=ctk.CTkFont(size=13),
            ).pack(anchor="w", pady=(6, 14))

            row = ctk.CTkFrame(self.body, fg_color="transparent")
            row.pack(fill="x", pady=(0, 12))
            ctk.CTkEntry(row, textvariable=self.wiz_resume, height=36, placeholder_text="Select your resume file...").pack(
                side="left", fill="x", expand=True
            )
            ctk.CTkButton(row, text="Browse...", width=100, height=36, command=self._browse_resume).pack(side="left", padx=(8, 0))

            self.wiz_autofill_btn = ctk.CTkButton(
                self.body,
                text="Auto-Fill Profile & Keywords (AI)",
                height=38,
                fg_color="#0284C7",
                hover_color="#0369A1",
                command=self._run_wizard_autofill,
            )
            self.wiz_autofill_btn.pack(anchor="w", pady=(6, 10))

            ctk.CTkLabel(self.body, textvariable=self.wiz_status, text_color="#38BDF8", wraplength=540, justify="left").pack(
                anchor="w", pady=(6, 0)
            )

        elif self.step == 2:
            self.step_subtitle.configure(text="Step 3 of 3 — Sign In to Naukri (One-Time)")
            self.back_btn.configure(state="normal")
            self.next_btn.configure(text="Finish & Open App")

            ctk.CTkLabel(
                self.body,
                text="Click below to open your real Chrome/Edge browser to Naukri.com.\nLog in once — your session stays saved locally on your PC.",
                justify="left",
                font=ctk.CTkFont(size=13),
            ).pack(anchor="w", pady=(6, 16))

            ctk.CTkButton(
                self.body,
                text="Open Naukri Login in Chrome / Edge",
                height=40,
                fg_color="#059669",
                hover_color="#047857",
                command=self._open_login,
            ).pack(anchor="w", pady=(0, 14))

            ctk.CTkLabel(
                self.body,
                text="Your Naukri password is never stored or sent anywhere.\nOnce logged in, close the browser window and click 'Finish & Open App'.",
                justify="left",
                text_color="#94A3B8",
                font=ctk.CTkFont(size=12),
            ).pack(anchor="w")

    def _browse_resume(self) -> None:
        chosen = filedialog.askopenfilename(
            title="Select Your Resume",
            filetypes=[("Resume Files", "*.pdf *.docx *.txt"), ("PDF Files", "*.pdf"), ("All Files", "*.*")],
        )
        if chosen:
            self.wiz_resume.set(chosen)
            self.parent_app.resume_path_var.set(chosen)

    def _run_wizard_autofill(self) -> None:
        api_key = self.wiz_api_key.get().strip()
        resume_str = self.wiz_resume.get().strip()
        if not api_key:
            messagebox.showwarning("Gemini Key Missing", "Please go back to Step 1 and enter your Gemini API Key.")
            return
        if not resume_str or not Path(resume_str).exists():
            messagebox.showwarning("Resume Missing", "Please select a valid resume file first.")
            return

        self.parent_app.gemini_key_var.set(api_key)
        self.parent_app.resume_path_var.set(resume_str)
        self.wiz_autofill_btn.configure(state="disabled")
        self.wiz_status.set("Analyzing resume with Gemini AI...")

        def _worker() -> None:
            try:
                extracted = extract_profile_and_keywords_from_resume(
                    Path(resume_str),
                    api_key,
                    self.parent_app.gemini_model_var.get().strip() or "gemini-3.8-flash",
                )
                self.after(0, lambda: self._on_autofill_done(extracted))
            except Exception as exc:
                # Bind now: Python clears `exc` when this block ends, before Tk may run the callback.
                self.after(0, lambda err=str(exc): self._on_autofill_err(err))

        threading.Thread(target=_worker, daemon=True).start()

    def _on_autofill_done(self, data: dict[str, Any]) -> None:
        if not self.winfo_exists():
            return
        self.wiz_autofill_btn.configure(state="normal")
        self.parent_app._apply_extracted_resume_data(data, show_popup=False)
        queries = data.get("search_queries") or []
        self.wiz_status.set(f"Done! Extracted {len(queries)} job keywords & filled your profile.")

    def _on_autofill_err(self, err: str) -> None:
        if not self.winfo_exists():
            return
        self.wiz_autofill_btn.configure(state="normal")
        self.wiz_status.set(f"Error: {err}")

    def _open_login(self) -> None:
        self.parent_app.gemini_key_var.set(self.wiz_api_key.get().strip())
        self.parent_app.resume_path_var.set(self.wiz_resume.get().strip())
        self.parent_app._open_naukri_login()

    def _prev_step(self) -> None:
        if self.step > 0:
            self.step -= 1
            self._render_step()

    def _finish(self) -> None:
        """Close the wizard and save, so it does not open again on the next start."""
        if self.parent_app._save_settings(silent=True):
            self.destroy()

    def _confirm_step(self) -> bool:
        """Check the current step, letting the user carry on without it if they choose to."""
        if self.step == 0 and not self.wiz_api_key.get().strip():
            return messagebox.askyesno(
                "Continue Without a Gemini Key?",
                "Without a key, the app cannot answer screening questions, so jobs that ask them are skipped.\n\n"
                "You can add a key later under 'Profile & Gemini AI'. Continue?",
            )
        resume = self.wiz_resume.get().strip()
        if self.step == 1 and resume and not Path(resume).is_file():
            messagebox.showwarning("Resume Not Found", "That resume file does not exist. Please choose it again.")
            return False
        return True

    def _next_step(self) -> None:
        if not self._confirm_step():
            return
        self.parent_app.gemini_key_var.set(self.wiz_api_key.get().strip())
        self.parent_app.resume_path_var.set(self.wiz_resume.get().strip())
        if self.step < 2:
            self.step += 1
            self._render_step()
        else:
            self._finish()


class NaukriAssistantApp(ctk.CTk):
    """Main modern desktop window for Naukri Job Search & Application Assistant."""

    def __init__(self) -> None:
        super().__init__()
        self.title("Naukri Job Search & Application Assistant")
        self.geometry("1040x700")
        self.minsize(920, 640)

        # Set window / taskbar icon
        ico_path = _resource_path("assets/app_icon.ico")
        if ico_path.exists():
            try:
                self.iconbitmap(str(ico_path))
            except Exception:
                pass

        self.is_first_launch = not config.USER_CONFIG_FILE.exists()
        self.cfg: dict[str, Any] = config.load_user_config()
        self.log_queue: queue.Queue[str] = queue.Queue()
        self.stop_event = threading.Event()
        self.worker_thread: threading.Thread | None = None

        self._setup_logging()
        self._init_vars()
        self._build_layout()
        self._load_config_into_ui(self.cfg)
        self._select_page("dashboard")
        self._poll_logs()

        if config.SETTINGS_LOAD_FAILED:
            self.after(
                350,
                lambda: messagebox.showwarning(
                    "Settings Reset",
                    "Your settings file was damaged, so safe defaults were loaded with Dry Run on.\n\n"
                    "Check your settings before the next run. A copy was kept as user_config.corrupt.",
                ),
            )
        if self.is_first_launch:
            self.after(350, self._open_setup_wizard)

    def _setup_logging(self) -> None:
        config.ensure_runtime_dirs()
        root_logger = logging.getLogger()
        root_logger.setLevel(logging.INFO)
        for h in list(root_logger.handlers):
            if isinstance(h, (QueueLogHandler, logging.FileHandler)):
                root_logger.removeHandler(h)
                h.close()
        try:
            root_logger.addHandler(create_file_handler())
        except OSError as exc:
            logging.warning("Could not create a log file: %s", exc)

        handler = QueueLogHandler(self.log_queue)
        handler.setFormatter(logging.Formatter("%(asctime)s | %(levelname)-7s | %(message)s", "%H:%M:%S"))
        root_logger.addHandler(handler)

    def _init_vars(self) -> None:
        # Dashboard & Search
        self.dry_run_var = ctk.BooleanVar(value=True)
        self.headless_var = ctk.BooleanVar(value=False)
        self.refresh_var = ctk.BooleanVar(value=True)
        self.status_var = ctk.StringVar(value="Idle")

        self.daily_cap_var = ctk.StringVar(value="25")
        self.exp_years_var = ctk.StringVar(value="3")
        self.freshness_var = ctk.StringVar(value="48")
        self.freshness_unit_var = ctk.StringVar(value="hours")
        self.max_pages_var = ctk.StringVar(value="2")
        self.resume_match_enabled_var = ctk.BooleanVar(value=False)
        self.resume_match_threshold_var = ctk.StringVar(value="65")

        # Profile & Gemini
        self.gemini_key_var = ctk.StringVar()
        self.gemini_model_var = ctk.StringVar(value="gemini-3.8-flash")
        self.resume_path_var = ctk.StringVar()
        self.resume_path_var.trace_add("write", lambda *_: self._update_resume_status_pill())
        self.stat_applied_var = ctk.StringVar(value="0")
        self.stat_dryrun_var = ctk.StringVar(value="0")
        self.stat_skipped_var = ctk.StringVar(value="0")
        self.stat_cap_var = ctk.StringVar(value="25")
        self.profile_vars: dict[str, ctk.StringVar] = {}
        for key in (
            "full_name",
            "total_experience",
            "current_ctc",
            "expected_ctc",
            "notice_period",
            "current_location",
            "preferred_locations",
            "willing_to_relocate",
            "skills",
            "additional_notes",
        ):
            self.profile_vars[key] = ctk.StringVar()

        # Email
        self.smtp_host_var = ctk.StringVar(value="smtp.gmail.com")
        self.smtp_port_var = ctk.StringVar(value="587")
        self.smtp_user_var = ctk.StringVar()
        self.smtp_pass_var = ctk.StringVar()
        self.notify_to_var = ctk.StringVar()

    def _build_layout(self) -> None:
        self.grid_columnconfigure(1, weight=1)
        self.grid_rowconfigure(0, weight=1)

        # Left Sidebar
        sidebar = ctk.CTkFrame(self, width=220, corner_radius=0, fg_color="#0F172A")
        sidebar.grid(row=0, column=0, sticky="nsew")
        sidebar.grid_propagate(False)

        brand_frame = ctk.CTkFrame(sidebar, fg_color="transparent")
        brand_frame.pack(fill="x", padx=16, pady=(20, 18))

        png_path = _resource_path("assets/app_icon.png")
        if png_path.exists():
            try:
                pil_img = Image.open(png_path)
                self._logo_img = ctk.CTkImage(light_image=pil_img, dark_image=pil_img, size=(38, 38))
                ctk.CTkLabel(brand_frame, image=self._logo_img, text="").pack(side="left", padx=(0, 10))
            except Exception:
                pass

        title_col = ctk.CTkFrame(brand_frame, fg_color="transparent")
        title_col.pack(side="left", fill="x")
        ctk.CTkLabel(title_col, text="Naukri Job", font=ctk.CTkFont(size=15, weight="bold"), text_color="#F8FAFC").pack(anchor="w")
        ctk.CTkLabel(title_col, text="AI Assistant", font=ctk.CTkFont(size=12), text_color="#38BDF8").pack(anchor="w")

        self.nav_buttons: dict[str, ctk.CTkButton] = {}
        nav_items = [
            ("dashboard", "Dashboard & Run"),
            ("applied", "Applied Jobs"),
            ("search", "Search & Limits"),
            ("profile", "Profile & Gemini AI"),
            ("email", "Email Notifications"),
        ]
        for key, label in nav_items:
            btn = ctk.CTkButton(
                sidebar,
                text=label,
                anchor="w",
                height=38,
                corner_radius=8,
                fg_color="transparent",
                hover_color="#1E293B",
                text_color="#CBD5E1",
                font=ctk.CTkFont(size=13),
                command=lambda k=key: self._select_page(k),
            )
            btn.pack(fill="x", padx=12, pady=3)
            self.nav_buttons[key] = btn

        # Bottom sidebar actions
        ctk.CTkButton(
            sidebar,
            text="Quick Setup Wizard",
            height=34,
            corner_radius=8,
            fg_color="#1E293B",
            hover_color="#334155",
            border_width=1,
            border_color="#334155",
            font=ctk.CTkFont(size=12),
            command=self._open_setup_wizard,
        ).pack(side="bottom", fill="x", padx=14, pady=(0, 16))

        # Main content area
        self.content = ctk.CTkFrame(self, fg_color="#111827", corner_radius=0)
        self.content.grid(row=0, column=1, sticky="nsew")
        self.content.grid_columnconfigure(0, weight=1)
        self.content.grid_rowconfigure(0, weight=1)

        self.pages: dict[str, ctk.CTkFrame] = {}
        self._build_dashboard_page()
        self._build_applied_page()
        self._build_search_page()
        self._build_profile_page()
        self._build_email_page()

    def _select_page(self, key: str) -> None:
        for k, page in self.pages.items():
            if k == key:
                page.grid(row=0, column=0, sticky="nsew")
            else:
                page.grid_forget()
        for k, btn in self.nav_buttons.items():
            if k == key:
                btn.configure(fg_color="#1D4ED8", text_color="#FFFFFF")
            else:
                btn.configure(fg_color="transparent", text_color="#CBD5E1")
        if key == "applied":
            self._refresh_applied_jobs()

    def _open_setup_wizard(self) -> None:
        SetupWizardModal(self)

    # ── Page 1: Dashboard & Run ───────────────────────────────────────────────
    def _build_dashboard_page(self) -> None:
        page = ctk.CTkFrame(self.content, fg_color="transparent")
        self.pages["dashboard"] = page

        # Top header bar
        hdr = ctk.CTkFrame(page, fg_color="transparent")
        hdr.pack(fill="x", padx=22, pady=(20, 10))
        hdr_left = ctk.CTkFrame(hdr, fg_color="transparent")
        hdr_left.pack(side="left")
        ctk.CTkLabel(hdr_left, text="Dashboard & Live Run", font=ctk.CTkFont(size=22, weight="bold")).pack(anchor="w")
        ctk.CTkLabel(
            hdr_left,
            text="Automated Naukri job search & AI questionnaire assistant",
            font=ctk.CTkFont(size=12),
            text_color="#94A3B8",
        ).pack(anchor="w")

        self.status_badge = ctk.CTkLabel(
            hdr,
            textvariable=self.status_var,
            fg_color="#1E293B",
            text_color="#38BDF8",
            corner_radius=12,
            padx=14,
            pady=5,
            font=ctk.CTkFont(size=12, weight="bold"),
        )
        self.status_badge.pack(side="right", anchor="n", pady=4)

        # Live KPI stat cards
        stats_row = ctk.CTkFrame(page, fg_color="transparent")
        stats_row.pack(fill="x", padx=22, pady=(2, 12))
        stat_specs = [
            ("Applied", self.stat_applied_var, "#4ADE80"),
            ("Dry-Run Verified", self.stat_dryrun_var, "#38BDF8"),
            ("Skipped / Failed", self.stat_skipped_var, "#FBBF24"),
            ("Daily Cap", self.stat_cap_var, "#A78BFA"),
        ]
        for idx, (label, var, color) in enumerate(stat_specs):
            stats_row.grid_columnconfigure(idx, weight=1)
            sc = ctk.CTkFrame(stats_row, fg_color="#1E293B", corner_radius=12, border_width=1, border_color="#334155")
            sc.grid(row=0, column=idx, sticky="ew", padx=(0 if idx == 0 else 6, 0 if idx == 3 else 6))
            ctk.CTkLabel(sc, text=label, font=ctk.CTkFont(size=11), text_color="#94A3B8").pack(anchor="w", padx=14, pady=(10, 0))
            ctk.CTkLabel(sc, textvariable=var, font=ctk.CTkFont(size=22, weight="bold"), text_color=color).pack(
                anchor="w", padx=14, pady=(2, 10)
            )

        # Action card
        card = ctk.CTkFrame(page, fg_color="#1E293B", corner_radius=12, border_width=1, border_color="#334155")
        card.pack(fill="x", padx=22, pady=(0, 12))

        btn_row = ctk.CTkFrame(card, fg_color="transparent")
        btn_row.pack(fill="x", padx=16, pady=(14, 10))

        self.login_btn = ctk.CTkButton(
            btn_row,
            text="1. Open Naukri Login",
            height=38,
            fg_color="#0F766E",
            hover_color="#115E59",
            command=self._open_naukri_login,
        )
        self.login_btn.pack(side="left", padx=(0, 10))

        self.start_btn = ctk.CTkButton(
            btn_row,
            text="2. Start Applying",
            height=38,
            fg_color="#2563EB",
            hover_color="#1D4ED8",
            command=self._start_run,
        )
        self.start_btn.pack(side="left", padx=(0, 10))

        self.stop_btn = ctk.CTkButton(
            btn_row,
            text="Stop",
            height=38,
            width=85,
            fg_color="#DC2626",
            hover_color="#B91C1C",
            state="disabled",
            command=self._stop_run,
        )
        self.stop_btn.pack(side="left", padx=(0, 10))

        ctk.CTkButton(
            btn_row,
            text="Save Settings",
            height=38,
            fg_color="#334155",
            hover_color="#475569",
            command=self._save_settings,
        ).pack(side="right")

        opt_row = ctk.CTkFrame(card, fg_color="transparent")
        opt_row.pack(fill="x", padx=16, pady=(0, 14))
        ctk.CTkCheckBox(opt_row, text="Dry Run (preview only, no final submit)", variable=self.dry_run_var).pack(
            side="left", padx=(0, 18)
        )
        ctk.CTkCheckBox(opt_row, text="Headless Browser", variable=self.headless_var).pack(side="left", padx=(0, 18))
        ctk.CTkCheckBox(opt_row, text="Refresh Naukri Profile", variable=self.refresh_var).pack(side="left")

        # Live log card
        log_hdr = ctk.CTkFrame(page, fg_color="transparent")
        log_hdr.pack(fill="x", padx=22, pady=(4, 4))
        ctk.CTkLabel(log_hdr, text="Live Activity Log", font=ctk.CTkFont(size=14, weight="bold")).pack(side="left")
        ctk.CTkButton(
            log_hdr,
            text="Clear Log",
            width=80,
            height=26,
            fg_color="#334155",
            hover_color="#475569",
            command=self._clear_log,
        ).pack(side="right")
        ctk.CTkButton(
            log_hdr,
            text="Find (Ctrl+F)",
            width=96,
            height=26,
            fg_color="#1E293B",
            hover_color="#334155",
            command=self._open_find_bar,
        ).pack(side="right", padx=(0, 6))

        self.find_bar = ctk.CTkFrame(page, fg_color="#1E293B", corner_radius=8)
        self.find_var = ctk.StringVar()
        self.find_var.trace_add("write", lambda *_: self._run_log_find())
        self.find_entry = ctk.CTkEntry(
            self.find_bar,
            textvariable=self.find_var,
            placeholder_text="Find in log...",
            height=28,
            fg_color="#0F172A",
            border_color="#334155",
        )
        self.find_entry.pack(side="left", fill="x", expand=True, padx=(8, 6), pady=6)
        self.find_entry.bind("<Return>", lambda _e: self._jump_find_match(1))
        self.find_entry.bind("<Shift-Return>", lambda _e: self._jump_find_match(-1))
        self.find_entry.bind("<Escape>", lambda _e: self._close_find_bar())

        self.find_count_lbl = ctk.CTkLabel(self.find_bar, text="0 / 0", width=56, text_color="#94A3B8", font=ctk.CTkFont(size=12))
        self.find_count_lbl.pack(side="left", padx=4)
        ctk.CTkButton(self.find_bar, text="Prev", width=52, height=26, fg_color="#334155", hover_color="#475569", command=lambda: self._jump_find_match(-1)).pack(side="left", padx=2)
        ctk.CTkButton(self.find_bar, text="Next", width=52, height=26, fg_color="#334155", hover_color="#475569", command=lambda: self._jump_find_match(1)).pack(side="left", padx=2)
        ctk.CTkButton(self.find_bar, text="✕", width=28, height=26, fg_color="transparent", hover_color="#475569", command=self._close_find_bar).pack(side="left", padx=(2, 6))
        self._find_matches: list[tuple[str, str]] = []
        self._find_idx: int = -1

        self.log_box = ctk.CTkTextbox(
            page,
            font=ctk.CTkFont(family="Consolas", size=12),
            fg_color="#0B1120",
            text_color="#E2E8F0",
            corner_radius=10,
            wrap="word",
        )
        self.log_box.pack(fill="both", expand=True, padx=22, pady=(2, 18))
        self.log_box.configure(state="disabled")
        self.log_box._textbox.tag_config("find_match", background="#854D0E", foreground="#FEF08A")
        self.log_box._textbox.tag_config("find_current", background="#0284C7", foreground="#FFFFFF")
        self.bind_all("<Control-f>", lambda _e: self._open_find_bar())
        self.bind_all("<Control-F>", lambda _e: self._open_find_bar())

    # ── Page 2: Search & Limits ───────────────────────────────────────────────
    def _build_applied_page(self) -> None:
        page = ctk.CTkFrame(self.content, fg_color="transparent")
        self.pages["applied"] = page
        page.grid_columnconfigure(0, weight=1)
        page.grid_rowconfigure(2, weight=1)

        header = ctk.CTkFrame(page, fg_color="transparent")
        header.grid(row=0, column=0, sticky="ew", padx=24, pady=(20, 8))
        ctk.CTkLabel(header, text="Daily Applied Jobs", font=ctk.CTkFont(size=20, weight="bold")).pack(anchor="w")
        ctk.CTkLabel(
            header,
            text="Filter by date and status, double-click a job to open it, or export the list to CSV.",
            text_color="#94A3B8",
            font=ctk.CTkFont(size=12),
        ).pack(anchor="w", pady=(2, 0))

        controls = ctk.CTkFrame(page, fg_color="#1E293B", corner_radius=12)
        controls.grid(row=1, column=0, sticky="ew", padx=24, pady=(4, 12))

        self.applied_day_var = ctk.StringVar(value=JobTracker.today_key())
        self.applied_status_var = ctk.StringVar(value=STATUS_LABELS["applied"])

        ctk.CTkLabel(controls, text="Date:", text_color="#CBD5E1").pack(side="left", padx=(14, 6), pady=12)
        self.applied_day_menu = ctk.CTkOptionMenu(
            controls,
            variable=self.applied_day_var,
            values=[JobTracker.today_key()],
            width=130,
            command=lambda _v: self._refresh_applied_jobs(),
        )
        self.applied_day_menu.pack(side="left", padx=(0, 14), pady=12)

        ctk.CTkLabel(controls, text="Status:", text_color="#CBD5E1").pack(side="left", padx=(0, 6), pady=12)
        ctk.CTkOptionMenu(
            controls,
            variable=self.applied_status_var,
            values=[ALL_STATUSES, *STATUS_LABELS.values()],
            width=165,
            command=lambda _v: self._refresh_applied_jobs(),
        ).pack(side="left", padx=(0, 14), pady=12)

        self.applied_count_label = ctk.CTkLabel(controls, text="0 jobs", text_color="#94A3B8", font=ctk.CTkFont(size=12))
        self.applied_count_label.pack(side="left", padx=(4, 0))

        ctk.CTkButton(
            controls, text="Export CSV", width=100, height=30, fg_color="#10B981", hover_color="#059669", command=self._export_applied_csv
        ).pack(side="right", padx=(6, 14), pady=12)
        self.open_job_btn = ctk.CTkButton(
            controls, text="Open Job", width=90, height=30, fg_color="#1D4ED8", hover_color="#2563EB", command=self._open_selected_job
        )
        self.open_job_btn.pack(side="right", padx=4, pady=12)
        ctk.CTkButton(
            controls, text="Refresh", width=80, height=30, fg_color="#334155", hover_color="#475569", command=self._refresh_applied_jobs
        ).pack(side="right", padx=4, pady=12)

        self._build_applied_table(page)

    def _build_applied_table(self, page: ctk.CTkFrame) -> None:
        """A native table: unlike one widget per job, it stays instant with thousands of jobs."""
        scale = self._get_window_scaling()
        style = ttk.Style(self)
        style.theme_use("clam")
        style.configure(
            "Jobs.Treeview",
            background="#1E293B",
            fieldbackground="#0F172A",
            foreground="#F8FAFC",
            borderwidth=0,
            bordercolor="#0F172A",
            lightcolor="#0F172A",
            darkcolor="#0F172A",
            rowheight=round(32 * scale),
            font=("Segoe UI", 11),
        )
        style.configure("Jobs.Treeview.Heading", background="#334155", foreground="#F8FAFC", relief="flat", font=("Segoe UI", 11, "bold"))
        style.map("Jobs.Treeview", background=[("selected", "#1D4ED8")], foreground=[("selected", "#FFFFFF")])
        style.map("Jobs.Treeview.Heading", background=[("active", "#475569")])

        frame = ctk.CTkFrame(page, fg_color="#0F172A", corner_radius=12)
        frame.grid(row=2, column=0, sticky="nsew", padx=24, pady=(0, 20))
        frame.grid_columnconfigure(0, weight=1)
        frame.grid_rowconfigure(0, weight=1)

        columns = {"title": ("Title", 290), "company": ("Company", 170), "status": ("Status", 120), "match": ("Match", 60), "time": ("Date", 145)}
        self.applied_table = ttk.Treeview(frame, columns=list(columns), show="headings", style="Jobs.Treeview", selectmode="browse")
        for key, (label, width) in columns.items():
            self.applied_table.heading(key, text=label, anchor="w")
            self.applied_table.column(key, width=round(width * scale), minwidth=round(50 * scale), stretch=key in ("title", "company"))
        scrollbar = ctk.CTkScrollbar(frame, command=self.applied_table.yview)
        self.applied_table.configure(yscrollcommand=scrollbar.set)
        self.applied_table.grid(row=0, column=0, sticky="nsew", padx=(8, 0), pady=8)
        scrollbar.grid(row=0, column=1, sticky="ns", padx=(0, 4), pady=8)
        self.applied_table.bind("<Double-1>", self._open_selected_job)
        self.applied_table.bind("<Return>", self._open_selected_job)

    def _filtered_jobs(self, tracker: JobTracker) -> list[dict[str, Any]]:
        day = self.applied_day_var.get()
        statuses = {label: status for status, label in STATUS_LABELS.items()}
        return tracker.get_jobs_by_day(
            day="all" if day == ALL_DATES else day,
            status=statuses.get(self.applied_status_var.get()),
        )

    def _refresh_applied_jobs(self) -> None:
        tracker = JobTracker()
        days = [*tracker.get_available_days(), ALL_DATES]
        self.applied_day_menu.configure(values=days)
        if self.applied_day_var.get() not in days:
            self.applied_day_var.set(days[0])

        jobs = self._filtered_jobs(tracker)
        self.applied_count_label.configure(text=f"{len(jobs)} job{'s' if len(jobs) != 1 else ''}")
        self.applied_table.delete(*self.applied_table.get_children())
        self.applied_urls = {}
        for job in jobs:
            row = self.applied_table.insert(
                "",
                "end",
                values=(
                    str(job.get("title") or "Untitled Role"),
                    str(job.get("company") or "Unknown Company"),
                    status_label(str(job.get("status") or "")),
                    match_percent(str(job.get("reason") or "")),
                    str(job.get("timestamp") or "").replace("T", " "),
                ),
            )
            self.applied_urls[row] = str(job.get("url") or "")

    def _open_selected_job(self, event: Any = None) -> None:
        if event is not None and event.type == tk.EventType.ButtonPress and not self.applied_table.identify_row(event.y):
            return
        selected = self.applied_table.selection()
        if not selected:
            messagebox.showinfo("Open Job", "Select a job in the list first.")
            return
        url = self.applied_urls.get(selected[0], "")
        if url.startswith(("https://", "http://")):
            webbrowser.open(url)

    def _export_applied_csv(self) -> None:
        jobs = self._filtered_jobs(JobTracker())
        day = self.applied_day_var.get()
        if not jobs:
            messagebox.showinfo("Export CSV", f"No jobs to export for {day} ({self.applied_status_var.get()}).")
            return

        save_path = filedialog.asksaveasfilename(
            title="Export Jobs to CSV",
            defaultextension=".csv",
            initialfile=f"naukri_jobs_{'all' if day == ALL_DATES else day}.csv",
            filetypes=[("CSV files", "*.csv"), ("All files", "*.*")],
        )
        if not save_path:
            return
        try:
            export_jobs_csv(jobs, save_path)
        except OSError as exc:
            messagebox.showerror("Export Failed", f"Could not save the file. If it is open in Excel, close it and try again.\n\n{exc}")
            return
        messagebox.showinfo("Export CSV", f"Exported {len(jobs)} jobs to:\n{save_path}")

    def _build_search_page(self) -> None:
        page = ctk.CTkScrollableFrame(self.content, fg_color="transparent")
        self.pages["search"] = page

        ctk.CTkLabel(page, text="Search & Application Limits", font=ctk.CTkFont(size=20, weight="bold")).pack(
            anchor="w", padx=22, pady=(20, 12)
        )

        card = ctk.CTkFrame(page, fg_color="#1E293B", corner_radius=12)
        card.pack(fill="x", padx=22, pady=(0, 16))

        ctk.CTkLabel(card, text="Job Search Keywords (one per line):", font=ctk.CTkFont(weight="bold")).pack(
            anchor="w", padx=16, pady=(14, 4)
        )
        self.queries_text = ctk.CTkTextbox(card, height=120, fg_color="#0F172A", corner_radius=8)
        self.queries_text.pack(fill="x", padx=16, pady=(0, 12))

        ctk.CTkLabel(card, text="Target Locations (comma-separated):", font=ctk.CTkFont(weight="bold")).pack(
            anchor="w", padx=16, pady=(4, 4)
        )
        self.locations_entry = ctk.CTkEntry(card, height=34, fg_color="#0F172A")
        self.locations_entry.pack(fill="x", padx=16, pady=(0, 14))

        grid = ctk.CTkFrame(card, fg_color="transparent")
        grid.pack(fill="x", padx=16, pady=(0, 16))
        fields = [
            ("Daily Application Cap", self.daily_cap_var),
            ("Experience (Years)", self.exp_years_var),
            ("Job Freshness", None),
            ("Max Pages per Keyword", self.max_pages_var),
        ]
        for idx, (label, var) in enumerate(fields):
            r, c = divmod(idx, 2)
            cell = ctk.CTkFrame(grid, fg_color="transparent")
            cell.grid(row=r, column=c, sticky="ew", padx=(0, 16), pady=6)
            grid.grid_columnconfigure(c, weight=1)
            ctk.CTkLabel(cell, text=label).pack(anchor="w")
            if var is None:
                row_f = ctk.CTkFrame(cell, fg_color="transparent")
                row_f.pack(fill="x", pady=(4, 0))
                ctk.CTkEntry(row_f, textvariable=self.freshness_var, height=34, fg_color="#0F172A").pack(
                    side="left", fill="x", expand=True, padx=(0, 8)
                )
                ctk.CTkOptionMenu(
                    row_f, variable=self.freshness_unit_var, values=["days", "hours"], width=90, height=34
                ).pack(side="right")
            else:
                ctk.CTkEntry(cell, textvariable=var, height=34, fg_color="#0F172A").pack(fill="x", pady=(4, 0))

        # Resume Match Filter row
        match_card = ctk.CTkFrame(page, fg_color="#1E293B", corner_radius=12)
        match_card.pack(fill="x", padx=22, pady=(0, 14))
        match_row = ctk.CTkFrame(match_card, fg_color="transparent")
        match_row.pack(fill="x", padx=16, pady=12)
        ctk.CTkSwitch(
            match_row,
            text="Filter by Resume Match",
            variable=self.resume_match_enabled_var,
            font=ctk.CTkFont(weight="bold"),
        ).pack(side="left")
        ctk.CTkLabel(match_row, text="Min %:", text_color="#94A3B8").pack(side="left", padx=(16, 6))
        ctk.CTkEntry(
            match_row,
            textvariable=self.resume_match_threshold_var,
            width=56,
            height=30,
            fg_color="#0F172A",
        ).pack(side="left")
        self.resume_status_pill = ctk.CTkLabel(
            match_row,
            text="⚠ No resume uploaded — match filter disabled",
            text_color="#F59E0B",
            font=ctk.CTkFont(size=12, weight="bold"),
        )
        self.resume_status_pill.pack(side="right")
        self._update_resume_status_pill()

        ctk.CTkButton(page, text="Save Search Settings", height=38, command=self._save_settings).pack(
            anchor="e", padx=22, pady=(0, 20)
        )

    # ── Page 3: Profile & Gemini AI ───────────────────────────────────────────
    def _build_profile_page(self) -> None:
        page = ctk.CTkScrollableFrame(self.content, fg_color="transparent")
        self.pages["profile"] = page

        ctk.CTkLabel(page, text="Profile & Gemini AI", font=ctk.CTkFont(size=20, weight="bold")).pack(
            anchor="w", padx=22, pady=(20, 12)
        )

        # Gemini & Resume card
        ai_card = ctk.CTkFrame(page, fg_color="#1E293B", corner_radius=12)
        ai_card.pack(fill="x", padx=22, pady=(0, 14))

        row1 = ctk.CTkFrame(ai_card, fg_color="transparent")
        row1.pack(fill="x", padx=16, pady=(14, 10))
        row1.grid_columnconfigure(0, weight=2)
        row1.grid_columnconfigure(1, weight=1)

        col_k = ctk.CTkFrame(row1, fg_color="transparent")
        col_k.grid(row=0, column=0, sticky="ew", padx=(0, 12))
        ctk.CTkLabel(col_k, text="Gemini API Key (BYOK):", font=ctk.CTkFont(weight="bold")).pack(anchor="w")
        ctk.CTkEntry(col_k, textvariable=self.gemini_key_var, show="*", height=34, fg_color="#0F172A").pack(
            fill="x", pady=(4, 0)
        )

        col_m = ctk.CTkFrame(row1, fg_color="transparent")
        col_m.grid(row=0, column=1, sticky="ew")
        ctk.CTkLabel(col_m, text="Gemini Model:", font=ctk.CTkFont(weight="bold")).pack(anchor="w")
        ctk.CTkComboBox(
            col_m,
            variable=self.gemini_model_var,
            values=config.GEMINI_MODEL_OPTIONS,
            height=34,
            fg_color="#0F172A",
            border_color="#334155",
            button_color="#2563EB",
            button_hover_color="#1D4ED8",
        ).pack(fill="x", pady=(4, 0))

        ctk.CTkLabel(ai_card, text="Resume File (PDF / DOCX / TXT):", font=ctk.CTkFont(weight="bold")).pack(
            anchor="w", padx=16, pady=(4, 4)
        )
        res_row = ctk.CTkFrame(ai_card, fg_color="transparent")
        res_row.pack(fill="x", padx=16, pady=(0, 16))
        ctk.CTkEntry(res_row, textvariable=self.resume_path_var, height=34, fg_color="#0F172A").pack(
            side="left", fill="x", expand=True
        )
        ctk.CTkButton(res_row, text="Browse...", width=95, height=34, command=self._browse_resume).pack(
            side="left", padx=(8, 8)
        )
        self.autofill_btn = ctk.CTkButton(
            res_row,
            text="Auto-Fill from Resume (AI)",
            height=34,
            fg_color="#0284C7",
            hover_color="#0369A1",
            command=self._autofill_from_resume,
        )
        self.autofill_btn.pack(side="left")

        # Candidate profile card
        prof_card = ctk.CTkFrame(page, fg_color="#1E293B", corner_radius=12)
        prof_card.pack(fill="x", padx=22, pady=(0, 16))
        ctk.CTkLabel(
            prof_card,
            text="Candidate Details (used by Gemini to answer Naukri questionnaires)",
            font=ctk.CTkFont(weight="bold"),
        ).pack(anchor="w", padx=16, pady=(14, 8))

        grid = ctk.CTkFrame(prof_card, fg_color="transparent")
        grid.pack(fill="x", padx=16, pady=(0, 16))
        profile_fields = [
            ("full_name", "Full Name"),
            ("total_experience", "Total Experience (e.g. 3 Years)"),
            ("current_ctc", "Current CTC (e.g. 8 LPA)"),
            ("expected_ctc", "Expected CTC (e.g. 12 LPA)"),
            ("notice_period", "Notice Period (e.g. 30 Days)"),
            ("current_location", "Current City"),
            ("preferred_locations", "Preferred Locations"),
            ("willing_to_relocate", "Willing to Relocate (Yes/No)"),
            ("skills", "Key Skills (comma-separated)"),
            ("additional_notes", "Additional Notes for AI"),
        ]
        for idx, (key, label) in enumerate(profile_fields):
            r, c = divmod(idx, 2)
            cell = ctk.CTkFrame(grid, fg_color="transparent")
            cell.grid(row=r, column=c, sticky="ew", padx=(0, 14), pady=5)
            grid.grid_columnconfigure(c, weight=1)
            ctk.CTkLabel(cell, text=label).pack(anchor="w")
            ctk.CTkEntry(cell, textvariable=self.profile_vars[key], height=32, fg_color="#0F172A").pack(
                fill="x", pady=(3, 0)
            )

        ctk.CTkButton(page, text="Save Profile & AI Settings", height=38, command=self._save_settings).pack(
            anchor="e", padx=22, pady=(0, 20)
        )

    # ── Page 4: Email Notifications ───────────────────────────────────────────
    def _build_email_page(self) -> None:
        page = ctk.CTkFrame(self.content, fg_color="transparent")
        self.pages["email"] = page

        ctk.CTkLabel(page, text="Email Notifications", font=ctk.CTkFont(size=20, weight="bold")).pack(
            anchor="w", padx=22, pady=(20, 12)
        )

        card = ctk.CTkFrame(page, fg_color="#1E293B", corner_radius=12)
        card.pack(fill="x", padx=22, pady=(0, 16))

        ctk.CTkLabel(
            card,
            text="Receive an email summary after every run (works with Gmail App Password).",
            text_color="#94A3B8",
        ).pack(anchor="w", padx=16, pady=(14, 10))

        email_fields = [
            ("SMTP Host", self.smtp_host_var, False),
            ("SMTP Port", self.smtp_port_var, False),
            ("Sender Email (SMTP User)", self.smtp_user_var, False),
            ("App Password", self.smtp_pass_var, True),
            ("Recipient Email (Notify To)", self.notify_to_var, False),
        ]
        for label, var, secret in email_fields:
            row = ctk.CTkFrame(card, fg_color="transparent")
            row.pack(fill="x", padx=16, pady=6)
            ctk.CTkLabel(row, text=label, width=210, anchor="w").pack(side="left")
            ctk.CTkEntry(row, textvariable=var, show="*" if secret else "", height=34, fg_color="#0F172A").pack(
                side="left", fill="x", expand=True
            )

        btn_row = ctk.CTkFrame(card, fg_color="transparent")
        btn_row.pack(fill="x", padx=16, pady=(14, 16))
        self.test_email_btn = ctk.CTkButton(
            btn_row,
            text="Send Test Email",
            fg_color="#0F766E",
            hover_color="#115E59",
            height=36,
            command=self._send_test_email,
        )
        self.test_email_btn.pack(side="left")
        ctk.CTkButton(btn_row, text="Save Email Settings", height=36, command=self._save_settings).pack(side="right")

    # ── Config Load / Save ────────────────────────────────────────────────────
    def _load_config_into_ui(self, cfg: dict[str, Any]) -> None:
        self.dry_run_var.set(bool(cfg.get("dry_run", True)))
        self.headless_var.set(bool(cfg.get("headless", False)))
        self.refresh_var.set(bool(cfg.get("enable_profile_refresh", True)))

        self.queries_text.delete("1.0", "end")
        self.queries_text.insert("1.0", "\n".join(cfg.get("search_queries", [])))
        self.locations_entry.delete(0, "end")
        self.locations_entry.insert(0, ", ".join(cfg.get("target_locations", [])))

        self.daily_cap_var.set(str(cfg.get("daily_cap", 25)))
        self.stat_cap_var.set(str(cfg.get("daily_cap", 25)))
        self.exp_years_var.set(str(cfg.get("experience_years", 3)))
        self.freshness_var.set(str(cfg.get("freshness_value", cfg.get("freshness_days", 7))))
        unit = str(cfg.get("freshness_unit", "days")).strip().lower()
        self.freshness_unit_var.set(unit if unit in ("days", "hours") else "days")
        self.max_pages_var.set(str(cfg.get("max_pages_per_query", 2)))
        self.resume_match_enabled_var.set(bool(cfg.get("resume_match_filter_enabled", False)))
        self.resume_match_threshold_var.set(str(cfg.get("resume_match_threshold", 65)))

        self.gemini_key_var.set(str(cfg.get("gemini_api_key", "")))
        saved_model = str(cfg.get("gemini_model", "gemini-3.8-flash")).strip()
        if saved_model == "gemini-2.5-flash" or not saved_model:
            saved_model = "gemini-3.8-flash"
        self.gemini_model_var.set(saved_model)
        self.resume_path_var.set(str(cfg.get("resume_path", "")))

        profile = cfg.get("candidate_profile", {}) or {}
        for key, var in self.profile_vars.items():
            var.set(str(profile.get(key, "")))

        self.smtp_host_var.set(str(cfg.get("smtp_host", "smtp.gmail.com")))
        self.smtp_port_var.set(str(cfg.get("smtp_port", 587)))
        self.smtp_user_var.set(str(cfg.get("smtp_user", "")))
        self.smtp_pass_var.set(str(cfg.get("smtp_password", "")))
        self.notify_to_var.set(str(cfg.get("notify_email_to", "")))

    def _collect_config_from_ui(self) -> dict[str, Any]:
        queries = [q.strip() for q in self.queries_text.get("1.0", "end").splitlines() if q.strip()]
        locations = [loc.strip() for loc in self.locations_entry.get().split(",") if loc.strip()]

        def number(var: ctk.StringVar, label: str, low: int, high: int) -> int:
            text = var.get().strip()
            if not text.isdecimal() or not low <= int(text) <= high:
                raise SettingsError(f"{label} must be a whole number from {low} to {high}.")
            return int(text)

        in_days = self.freshness_unit_var.get() == "days"
        freshness = number(self.freshness_var, "Job Freshness", 1, 30 if in_days else 720)

        return {
            "search_queries": queries,
            "target_locations": locations,
            "experience_years": number(self.exp_years_var, "Experience", 0, 50),
            "freshness_days": freshness if in_days else (freshness + 23) // 24,
            "freshness_unit": self.freshness_unit_var.get(),
            "freshness_value": freshness,
            "max_pages_per_query": number(self.max_pages_var, "Max Pages", 1, 20),
            "daily_cap": number(self.daily_cap_var, "Daily Cap", 1, 200),
            "min_delay_seconds": float(self.cfg.get("min_delay_seconds", 4.0)),
            "max_delay_seconds": float(self.cfg.get("max_delay_seconds", 9.0)),
            "dry_run": bool(self.dry_run_var.get()),
            "headless": bool(self.headless_var.get()),
            "enable_profile_refresh": bool(self.refresh_var.get()),
            "resume_match_filter_enabled": bool(self.resume_match_enabled_var.get()),
            "resume_match_threshold": number(self.resume_match_threshold_var, "Minimum Match", 0, 100),
            "local_browser_path": str(self.cfg.get("local_browser_path", "")),
            "resume_path": self.resume_path_var.get().strip(),
            "gemini_api_key": self.gemini_key_var.get().strip(),
            "gemini_model": self.gemini_model_var.get().strip() or "gemini-3.8-flash",
            "smtp_host": self.smtp_host_var.get().strip() or "smtp.gmail.com",
            "smtp_port": number(self.smtp_port_var, "SMTP Port", 1, 65535),
            "smtp_user": self.smtp_user_var.get().strip(),
            "smtp_password": self.smtp_pass_var.get().strip(),
            "notify_email_to": self.notify_to_var.get().strip(),
            "candidate_profile": {k: v.get().strip() for k, v in self.profile_vars.items()},
        }

    def _save_settings(self, silent: bool = False) -> bool:
        """Save what is on screen. Returns False, after telling the user, if something is invalid."""
        try:
            self.cfg = self._collect_config_from_ui()
        except SettingsError as exc:
            messagebox.showwarning("Check Your Settings", str(exc))
            return False
        self.stat_cap_var.set(str(self.cfg["daily_cap"]))
        if not config.save_user_config(self.cfg):
            messagebox.showwarning(
                "Key Not Saved",
                "Windows Credential Manager did not accept your API key or password.\n"
                "It will work until you close the app, but you will need to enter it again.",
            )
        if not silent:
            messagebox.showinfo("Settings Saved", f"Saved configuration to:\n{config.USER_CONFIG_FILE}")
        return True

    # ── Actions ───────────────────────────────────────────────────────────────
    def _browse_resume(self) -> None:
        chosen = filedialog.askopenfilename(
            title="Select Your Resume",
            filetypes=[("Resume Files", "*.pdf *.docx *.txt"), ("PDF Files", "*.pdf"), ("All Files", "*.*")],
        )
        if chosen:
            self.resume_path_var.set(chosen)

    def _autofill_from_resume(self) -> None:
        resume_str = self.resume_path_var.get().strip()
        api_key = self.gemini_key_var.get().strip()
        if not resume_str or not Path(resume_str).exists():
            messagebox.showwarning("Resume Required", "Please click 'Browse...' and select your resume file first.")
            return
        if not api_key:
            messagebox.showwarning("Gemini API Key Required", "Please enter your Gemini API Key first.")
            return

        self.autofill_btn.configure(state="disabled")
        self.status_var.set("Analyzing resume with Gemini AI...")

        def _worker() -> None:
            try:
                extracted = extract_profile_and_keywords_from_resume(
                    Path(resume_str),
                    api_key,
                    self.gemini_model_var.get().strip() or "gemini-3.8-flash",
                )
                self.after(0, lambda: self._apply_extracted_resume_data(extracted, show_popup=True))
            except Exception as exc:
                self.after(0, lambda err=str(exc): self._on_autofill_error(err))

        threading.Thread(target=_worker, daemon=True).start()

    def _apply_extracted_resume_data(self, data: dict[str, Any], show_popup: bool = True) -> None:
        self.autofill_btn.configure(state="normal")
        self.status_var.set("Idle")

        queries = data.get("search_queries")
        if isinstance(queries, list) and queries:
            cleaned = [str(q).strip() for q in queries if str(q).strip()]
            if cleaned:
                self.queries_text.delete("1.0", "end")
                self.queries_text.insert("1.0", "\n".join(cleaned))

        if data.get("experience_years") is not None:
            try:
                self.exp_years_var.set(str(int(data["experience_years"])))
            except (TypeError, ValueError):
                pass

        for key in ("full_name", "total_experience", "current_location", "skills"):
            val = str(data.get(key, "") or "").strip()
            if val and key in self.profile_vars:
                self.profile_vars[key].set(val)

        if self._save_settings(silent=True) and show_popup:
            messagebox.showinfo(
                "Auto-Fill Complete",
                "Gemini AI extracted your profile details and tailored job search keywords!\n"
                "Check the 'Search & Limits' tab to review your keywords.",
            )

    def _on_autofill_error(self, error_msg: str) -> None:
        self.autofill_btn.configure(state="normal")
        self.status_var.set("Idle")
        messagebox.showerror("Auto-Fill Failed", f"Could not auto-fill from resume:\n\n{error_msg}")

    def _open_naukri_login(self) -> None:
        if not self._save_settings(silent=True):
            return
        try:
            launch_login_browser()
            messagebox.showinfo(
                "Naukri Login Opened",
                "Your local Chrome/Edge browser has opened to Naukri.com.\n\n"
                "1. Log in to your Naukri account.\n"
                "2. Close that browser window. Your session stays saved.\n"
                "3. Click '2. Start Applying' when ready.",
            )
        except ProfileInUseError as exc:
            messagebox.showinfo("Browser Already Open", str(exc))
        except Exception as exc:
            messagebox.showerror("Browser Launch Error", str(exc))

    def _send_test_email(self) -> None:
        if not self._save_settings(silent=True):
            return
        if not (config.SMTP_USER and config.SMTP_PASSWORD and config.NOTIFY_EMAIL_TO):
            messagebox.showwarning("Email Settings Missing", "Please fill Sender Email, App Password, and Recipient Email.")
            return
        recipient = config.NOTIFY_EMAIL_TO
        self.test_email_btn.configure(state="disabled", text="Sending...")

        def _finish(show: Callable[..., Any], title: str, message: str) -> None:
            self.test_email_btn.configure(state="normal", text="Send Test Email")
            show(title, message)

        def _worker() -> None:
            # A slow mail server can take 20 seconds, so this must not run on the window's thread.
            try:
                _send_email(
                    subject="Naukri Job Assistant — Test Email",
                    body="Your SMTP email notification settings are working properly!",
                )
                result = (messagebox.showinfo, "Test Email", f"Test email sent successfully to {recipient}!")
            except Exception as exc:
                result = (messagebox.showerror, "Test Email Failed", str(exc))
            self.after(0, lambda: _finish(*result))

        threading.Thread(target=_worker, daemon=True).start()

    def _start_run(self) -> None:
        if self.worker_thread and self.worker_thread.is_alive():
            return
        if not self._save_settings(silent=True):
            return
        if not config.SEARCH_QUERIES:
            messagebox.showwarning("No Keywords", "Please enter at least one job search keyword in 'Search & Limits'.")
            return
        if not config.DRY_RUN:
            remaining = JobTracker().remaining_daily_quota(config.DAILY_CAP)
            if remaining <= 0:
                messagebox.showinfo("Daily Cap Reached", f"You have reached today's cap of {config.DAILY_CAP} applications.")
                return
            if not messagebox.askyesno(
                "Submit Real Applications?",
                f"Dry Run is off. This will submit up to {remaining} real application(s) on Naukri.\n\nContinue?",
                icon="warning",
                default="no",
            ):
                return

        self.stop_event.clear()
        self.stat_applied_var.set("0")
        self.stat_dryrun_var.set("0")
        self.stat_skipped_var.set("0")
        self.stat_cap_var.set(str(config.DAILY_CAP))
        self.start_btn.configure(state="disabled")
        self.stop_btn.configure(state="normal")
        self.status_var.set("Running...")
        self.status_badge.configure(text_color="#4ADE80")
        self._select_page("dashboard")

        self.worker_thread = threading.Thread(target=self._run_worker, daemon=True)
        self.worker_thread.start()

    def _stop_run(self) -> None:
        self.stop_event.set()
        self.status_var.set("Stopping...")
        self.status_badge.configure(text_color="#FBBF24")
        self.stop_btn.configure(state="disabled")
        logging.info("Stop requested by user — finishing current step...")

    def _update_resume_status_pill(self) -> None:
        if not hasattr(self, "resume_status_pill"):
            return
        raw_path = (self.resume_path_var.get() or "").strip()
        if raw_path and Path(raw_path).exists():
            name = Path(raw_path).name
            self.resume_status_pill.configure(
                text=f"✓ Resume: {name}",
                text_color="#10B981",
            )
        else:
            self.resume_status_pill.configure(
                text="⚠ No resume uploaded — match filter disabled",
                text_color="#F59E0B",
            )

    def _run_worker(self) -> None:
        """Run the automation and always re-enable the Start button, whatever goes wrong."""
        try:
            self._run_automation_worker()
        except (SessionExpiredError, SiteBlockedError, ProfileInUseError) as exc:
            logging.error("%s", exc)
            self.after(0, lambda msg=str(exc): messagebox.showwarning("Run Stopped", msg))
        except Exception as exc:
            logging.exception("Automation run failed: %s", exc)
        finally:
            self.after(0, self._on_run_finished)

    def _run_automation_worker(self) -> None:
        tracker = JobTracker()
        solver = QuestionnaireSolver()
        active_resume_path = config.RESUME_PATH
        resume_text = extract_resume_text(active_resume_path) if config.RESUME_MATCH_FILTER_ENABLED else ""
        if config.RESUME_MATCH_FILTER_ENABLED and not resume_text.strip():
            resume_text = build_candidate_context("")
            if resume_text.strip():
                logging.info(
                    "PDF '%s' has no selectable text; using saved Candidate Profile context (%d chars) for Resume Match Filter.",
                    active_resume_path.name if active_resume_path else "none",
                    len(resume_text),
                )
        if config.RESUME_MATCH_FILTER_ENABLED:
            logging.info(
                "Resume Match Filter: ON (min=%d%%, resume=%s, chars=%d)",
                config.RESUME_MATCH_THRESHOLD,
                active_resume_path.name if active_resume_path else "none",
                len(resume_text),
            )
        if config.RESUME_MATCH_FILTER_ENABLED and not resume_text.strip():
            logging.warning("Resume match filter enabled, but no readable resume found; filter disabled for this run.")
        applied_jobs: list[dict[str, str]] = []
        skipped_external = 0
        skipped_low_match = 0
        skipped_external_jobs: list[tuple[str, str, str]] = []
        already_applied = 0
        failed_count = 0
        dry_run_count = 0
        unconfirmed_count = 0
        blocked_streak = 0
        # Settings can be edited while a run is active, so this run keeps the mode it was started in.
        dry_run = config.DRY_RUN
        run_limit = config.DAILY_CAP if dry_run else tracker.remaining_daily_quota(config.DAILY_CAP)

        logging.info("=== Starting Naukri Automation Run (dry_run=%s, limit=%d) ===", dry_run, run_limit)
        with open_browser(headless=config.HEADLESS) as (_context, page):
            if not verify_session(page):
                raise SessionExpiredError("You are not logged in to Naukri. Click '1. Open Naukri Login' first.")

            if config.ENABLE_PROFILE_REFRESH and not self.stop_event.is_set():
                try:
                    refresh_profile(page, dry_run=dry_run)
                except Exception as exc:
                    logging.warning("Profile refresh skipped due to error: %s", exc)

            if self.stop_event.is_set():
                return

            jobs = collect_jobs(
                page,
                queries=config.SEARCH_QUERIES,
                locations=config.TARGET_LOCATIONS,
                max_pages_per_query=config.MAX_PAGES_PER_QUERY,
                should_stop=self.stop_event.is_set,
            )
            logging.info("Scraped %d unique job(s).", len(jobs))

            for job in jobs:
                if self.stop_event.is_set():
                    logging.info("Run stopped by user.")
                    break
                if len(applied_jobs) + unconfirmed_count + dry_run_count >= run_limit:
                    logging.info("Reached this run's limit (%d).", run_limit)
                    break
                if tracker.already_processed(job.job_id):
                    continue

                outcome = safe_apply_to_job(
                    page,
                    job,
                    solver,
                    dry_run=dry_run,
                    resume_text=resume_text,
                    match_filter_enabled=config.RESUME_MATCH_FILTER_ENABLED,
                    match_threshold=config.RESUME_MATCH_THRESHOLD,
                )
                tracker.record_job(
                    job_id=job.job_id,
                    title=job.title,
                    company=job.company,
                    url=job.url,
                    query=job.query,
                    status=outcome.status,
                    reason=outcome.reason,
                )

                blocked_streak = blocked_streak + 1 if outcome.status == "blocked" else 0
                if blocked_streak >= BLOCKED_STREAK_LIMIT:
                    raise SiteBlockedError(BLOCKED_RUN_MESSAGE)

                if outcome.status == "applied":
                    if outcome.match_score is not None:
                        logging.info("[%d%% Match] Applied: %s @ %s", outcome.match_score, job.title, job.company)
                    applied_jobs.append({"title": job.title, "company": job.company, "url": job.url})
                elif outcome.status == "dry_run":
                    if outcome.match_score is not None:
                        logging.info("[%d%% Match] Dry-Run: %s @ %s", outcome.match_score, job.title, job.company)
                    dry_run_count += 1
                elif outcome.status == "skipped_external":
                    skipped_external += 1
                    skipped_external_jobs.append((job.title, job.company, job.url))
                elif outcome.status == "skipped_low_match":
                    skipped_low_match += 1
                    logging.info("[Low Match] Skipped %s @ %s (%s)", job.title, job.company, outcome.reason)
                elif outcome.status == "already_applied_on_site":
                    already_applied += 1
                elif outcome.status == "unconfirmed":
                    unconfirmed_count += 1
                    logging.warning("Not confirmed, please check on Naukri: %s @ %s", job.title, job.company)
                else:
                    failed_count += 1

                self.after(
                    0,
                    lambda a=len(applied_jobs), d=dry_run_count, s=(skipped_external + skipped_low_match + already_applied + unconfirmed_count + failed_count): (
                        self.stat_applied_var.set(str(a)),
                        self.stat_dryrun_var.set(str(d)),
                        self.stat_skipped_var.set(str(s)),
                    ),
                )

                # Waits like human_delay, but pressing Stop ends it at once.
                self.stop_event.wait(random.uniform(config.MIN_DELAY_SECONDS, config.MAX_DELAY_SECONDS))

        logging.info(
            "=== Run Finished | Applied: %d | Not Confirmed: %d | Dry-Run: %d | Already Applied: %d | External Skipped: %d | Failed/Skipped: %d ===",
            len(applied_jobs),
            unconfirmed_count,
            dry_run_count,
            already_applied,
            skipped_external,
            failed_count,
        )

        if config.SMTP_USER and config.SMTP_PASSWORD and config.NOTIFY_EMAIL_TO:
            lines = [
                f"Run Date: {datetime.now().strftime('%Y-%m-%d %H:%M')}",
                f"Applied: {len(applied_jobs)}",
                f"Not Confirmed (check on Naukri): {unconfirmed_count}",
                f"Dry-Run Verified: {dry_run_count}",
                f"Already Applied: {already_applied}",
                f"External Skipped: {skipped_external}",
                f"Failed/Skipped: {failed_count}",
            ]
            if applied_jobs:
                lines.append("\nApplied Jobs:")
                for j in applied_jobs:
                    lines.append(f"- {j['title']} @ {j['company']} ({j['url']})")
            plain_skipped, html_skipped = build_skipped_external_sections(skipped_external_jobs)
            body = "\n".join(lines) + plain_skipped

            html_lines = [
                f"<p><strong>Run Date:</strong> {html.escape(datetime.now().strftime('%Y-%m-%d %H:%M'))}<br>"
                f"<strong>Applied:</strong> {len(applied_jobs)}<br>"
                f"<strong>Not Confirmed (check on Naukri):</strong> {unconfirmed_count}<br>"
                f"<strong>Dry-Run Verified:</strong> {dry_run_count}<br>"
                f"<strong>Already Applied:</strong> {already_applied}<br>"
                f"<strong>External Skipped:</strong> {skipped_external}<br>"
                f"<strong>Failed/Skipped:</strong> {failed_count}</p>"
            ]
            if applied_jobs:
                items = "".join(
                    f'<li><strong>{html.escape(j["title"])}</strong> @ {html.escape(j["company"])} — '
                    f'<a href="{html.escape(j["url"], quote=True)}">Job Link</a></li>'
                    for j in applied_jobs
                )
                html_lines.append(f"<p><strong>Applied Jobs:</strong></p><ul>{items}</ul>")
            if html_skipped:
                html_lines.append(html_skipped)

            send_summary_notification(
                subject=f"Naukri Run Summary: {len(applied_jobs)} Applied",
                body=body,
                html_body="\n".join(html_lines),
            )

    def _on_run_finished(self) -> None:
        self.start_btn.configure(state="normal")
        self.stop_btn.configure(state="disabled")
        self.status_var.set("Idle")
        self.status_badge.configure(text_color="#38BDF8")

    def _open_find_bar(self) -> None:
        self._select_page("dashboard")
        if not self.find_bar.winfo_ismapped():
            self.find_bar.pack(fill="x", padx=22, pady=(0, 6), before=self.log_box)
        self.find_entry.focus_set()
        self.find_entry.select_range(0, "end")
        self._run_log_find()

    def _close_find_bar(self) -> None:
        if self.find_bar.winfo_ismapped():
            self.find_bar.pack_forget()
        tb = self.log_box._textbox
        tb.tag_remove("find_match", "1.0", "end")
        tb.tag_remove("find_current", "1.0", "end")
        self._find_matches = []
        self._find_idx = -1

    def _run_log_find(self) -> None:
        tb = self.log_box._textbox
        tb.tag_remove("find_match", "1.0", "end")
        tb.tag_remove("find_current", "1.0", "end")
        self._find_matches = []
        self._find_idx = -1
        query = self.find_var.get()
        if not query:
            self.find_count_lbl.configure(text="0 / 0")
            return
        start = "1.0"
        while True:
            pos = tb.search(query, start, stopindex="end", nocase=True)
            if not pos:
                break
            end = f"{pos}+{len(query)}c"
            tb.tag_add("find_match", pos, end)
            self._find_matches.append((pos, end))
            start = end
        if self._find_matches:
            self._find_idx = 0
            self._highlight_current_match()
        else:
            self.find_count_lbl.configure(text="0 / 0")

    def _jump_find_match(self, delta: int) -> None:
        if not self._find_matches:
            return
        self._find_idx = (self._find_idx + delta) % len(self._find_matches)
        self._highlight_current_match()

    def _highlight_current_match(self) -> None:
        tb = self.log_box._textbox
        tb.tag_remove("find_current", "1.0", "end")
        pos, end = self._find_matches[self._find_idx]
        tb.tag_add("find_current", pos, end)
        tb.see(pos)
        self.find_count_lbl.configure(text=f"{self._find_idx + 1} / {len(self._find_matches)}")

    def _clear_log(self) -> None:
        self.log_box.configure(state="normal")
        self.log_box.delete("1.0", "end")
        self.log_box.configure(state="disabled")
        self._run_log_find()

    def _poll_logs(self) -> None:
        try:
            while True:
                msg = self.log_queue.get_nowait()
                self.log_box.configure(state="normal")
                self.log_box.insert("end", msg + "\n")
                self.log_box.see("end")
                self.log_box.configure(state="disabled")
        except queue.Empty:
            pass
        self.after(150, self._poll_logs)


def main() -> None:
    app = NaukriAssistantApp()
    app.mainloop()


if __name__ == "__main__":
    main()


"""BioSentry's doodle-inspired desktop dashboard."""

import queue
import threading
import time
import tkinter as tk

import customtkinter as ctk
import cv2
from app.frontend.screen_dimmer import ScreenBrightnessDimmer, WindowDimmer
from app.frontend.hotkeys import GlobalHotkeyManager

from PIL import Image, ImageTk
try:
    from winotify import Notification
except ImportError:
    Notification = None

from app.backend.camera import Camera
from app.backend.wellness_engine import WellnessEngine
from app.config import BLINK_RATE_WINDOW_SECONDS
from app.frontend.components import (
    PAPER,
    INK,
    MUTED,
    PINK,
    GREEN,
    YELLOW,
    PANEL,
    make_card,
    make_button,
    make_doodle_strip,
    make_metric,
)


class BioSentryDashboard(ctk.CTk):
    def __init__(self):
        super().__init__()

        self.title("BioSentry | Your Desk Wellness Companion")
        self.geometry("1400x900")
        self.minsize(1050, 720)
        self.configure(fg_color=PAPER)

        ctk.set_appearance_mode("light")
        ctk.set_default_color_theme("green")

        self.camera = None
        self.engine = None
        self.running = False
        self.paused = False
        self.after_id = None
        self.worker_thread = None
        self.worker_stop = None
        self.worker_pause = None
        self.worker_results = queue.Queue(maxsize=1)
        self.worker_generation = 0
        self.frame_count = 0
        self.started_at = None
        self.last_photo = None
        self._posture_alert_notified = False
        self._hydration_alert_notified = False
        self._latest_should_dim_screen = False
        self.dimming_enabled = True
        self._eye_dimming_snoozed = False

        # Screen-dimming state.
        self.screen_is_dimmed = False
        self.desktop_dimmer = None
        self.shortcut_manager = None
        self._dimmer_sync_job = None

        self._build_ui()

        # Prefer changing hardware backlight; use a window layer only where
        # the display driver does not expose brightness controls.
        try:
            self.desktop_dimmer = ScreenBrightnessDimmer()
            self.dimming_status.configure(
                text="Display brightness control ready"
            )
        except Exception as brightness_error:
            try:
                self.desktop_dimmer = WindowDimmer(self, opacity=0.48)
                self.dimming_status.configure(
                    text="Hardware brightness unavailable; app-window dimming fallback"
                )
            except Exception as window_error:
                self.dimming_status.configure(
                    text=f"Brightness unavailable: {brightness_error}; {window_error}"
                )
        self._register_action_hotkeys()
        self._bind_app_shortcuts()

        self.protocol("WM_DELETE_WINDOW", self.on_close)
        self.bind("<Configure>", self._on_root_configure, add="+")
        self.bind("<FocusOut>", self._on_root_focus_out, add="+")
        self.bind("<FocusIn>", self._on_root_focus_in, add="+")

    def _register_action_hotkeys(self):
        """Start one dedicated Windows message pump for global shortcuts."""
        bindings = (
            (0xB110, ord("W"), "Ctrl+Alt+W log water", self.log_water),
            (0xB111, ord("S"), "Ctrl+Alt+S snooze 10 min", self.snooze_water),
            (0xB112, ord("E"), "Ctrl+Alt+E eye discomfort/feeling better",
             self.report_eye_discomfort),
            (0xB113, 0x7A, "Ctrl+Alt+F11 restore brightness",
             self.restore_dim_shortcut),
        )
        self.shortcut_manager = GlobalHotkeyManager(self, bindings)
        registered = self.shortcut_manager.registered_labels
        failed = self.shortcut_manager.failed_labels
        conflicts = self.shortcut_manager.conflict_labels
        if registered:
            self.shortcut_help.configure(
                text="Global shortcuts: " + "; ".join(registered)
                + (
                    ". In use elsewhere: " + "; ".join(conflicts)
                    if conflicts
                    else ". Not registered: " + "; ".join(failed)
                    if failed
                    else "."
                )
            )
        else:
            self.shortcut_help.configure(
                text=(
                    "Global shortcuts unavailable"
                    + (
                        ": keys are already in use. Close other BioSentry "
                        "instances."
                        if conflicts
                        else "."
                    )
                    + " App-focused shortcuts are also enabled."
                )
            )

    def _bind_app_shortcuts(self):
        """Keep action keys usable if Windows blocks a global registration."""
        bindings = (
            ("<Control-Alt-w>", self.log_water),
            ("<Control-Alt-s>", self.snooze_water),
            ("<Control-Alt-e>", self.report_eye_discomfort),
            ("<Control-Alt-F11>", self.restore_dim_shortcut),
            ("<Control-Alt-Shift-w>", self.log_water),
            ("<Control-Alt-Shift-s>", self.snooze_water),
            ("<Control-Alt-Shift-e>", self.report_eye_discomfort),
            ("<Control-Alt-Shift-F11>", self.restore_dim_shortcut),
        )
        for sequence, callback in bindings:
            self.bind_all(
                sequence,
                lambda event, action=callback: self._run_shortcut(action),
                add="+",
            )

    @staticmethod
    def _run_shortcut(callback):
        callback()
        return "break"

    def restore_dim_shortcut(self):
        """Restore the saved brightness or reveal the fallback app window."""
        if isinstance(self.desktop_dimmer, ScreenBrightnessDimmer):
            try:
                self.desktop_dimmer.restore()
                self.dimming_status.configure(
                    text="Display brightness restored by Ctrl+Alt+F11"
                )
            except Exception:
                self.dimming_status.configure(
                    text="Could not restore brightness; use device brightness keys"
                )
        elif isinstance(self.desktop_dimmer, WindowDimmer):
            self.desktop_dimmer.manual_off = True
            self.desktop_dimmer.hide()

    def _build_ui(self):
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(1, weight=1)

        # Header.
        header = ctk.CTkFrame(self, fg_color="transparent")
        header.grid(row=0, column=0, sticky="ew", padx=24, pady=(16, 8))
        header.grid_columnconfigure(1, weight=1)

        brand = ctk.CTkFrame(header, fg_color="transparent")
        brand.grid(row=0, column=0, sticky="w")

        ctk.CTkLabel(
            brand,
            text="BioSentry",
            font=("Comic Sans MS", 38, "bold"),
            text_color=INK,
        ).pack(anchor="w")

        ctk.CTkLabel(
            brand,
            text="your personal desk wellness companion  ♡",
            font=("Comic Sans MS", 14),
            text_color=MUTED,
        ).pack(anchor="w")

        nav = ctk.CTkFrame(header, fg_color="transparent")
        nav.grid(row=0, column=1, sticky="e", padx=15)

        ctk.CTkLabel(
            nav,
            text="small breaks, big difference ✳",
            font=("Comic Sans MS", 16),
            text_color=INK,
        ).pack(anchor="e")

        self.session_badge = ctk.CTkLabel(
            header,
            text="● NOT STARTED",
            font=("Comic Sans MS", 12, "bold"),
            text_color=MUTED,
        )
        self.session_badge.grid(
            row=0, column=2, sticky="e", padx=(12, 0)
        )

        # Main content.
        content = ctk.CTkFrame(self, fg_color="transparent")
        content.grid(row=1, column=0, sticky="nsew", padx=22, pady=8)
        content.grid_columnconfigure(0, weight=5)
        content.grid_columnconfigure(1, weight=4)
        content.grid_rowconfigure(0, weight=1)

        left = ctk.CTkFrame(content, fg_color="transparent")
        left.grid(row=0, column=0, sticky="nsew", padx=(0, 10))
        left.grid_columnconfigure(0, weight=1)
        left.grid_rowconfigure(0, weight=1)

        right = ctk.CTkFrame(content, fg_color="transparent")
        right.grid(row=0, column=1, sticky="nsew", padx=(10, 0))
        right.grid_columnconfigure((0, 1), weight=1)
        right.grid_rowconfigure((0, 1), weight=1)

        # Camera panel.
        camera_card = make_card(left, "Your little corner of focus", "📷")
        camera_card.grid(row=0, column=0, sticky="nsew")
        camera_card.grid_rowconfigure(2, weight=1)
        camera_card.grid_columnconfigure(0, weight=1)

        self.camera_view = tk.Canvas(
            camera_card.body,
            bg="#E8E0D2",
            highlightthickness=1,
            highlightbackground=INK,
            height=350,
        )
        self.camera_view.pack(fill="both", expand=True, pady=(3, 8))
        self.camera_view.create_text(
            300,
            160,
            text="♡\nYour camera preview will appear here\n\n"
                 "Press Start to begin your session",
            fill=INK,
            font=("Comic Sans MS", 17),
            justify="center",
            tags="placeholder",
        )

        camera_status = ctk.CTkFrame(
            camera_card.body,
            fg_color="transparent",
        )
        camera_status.pack(fill="x")

        self.posture_summary = ctk.CTkLabel(
            camera_status,
            text="Posture: waiting to start",
            fg_color=YELLOW,
            text_color=INK,
            corner_radius=12,
            font=("Comic Sans MS", 13, "bold"),
            padx=12,
            pady=8,
        )
        self.posture_summary.pack(
            side="left", fill="x", expand=True, padx=(0, 6)
        )

        self.session_time_label = ctk.CTkLabel(
            camera_status,
            text="Session: 00:00",
            font=("Comic Sans MS", 13),
            text_color=INK,
        )
        self.session_time_label.pack(side="right", padx=6)

        controls = ctk.CTkFrame(left, fg_color="transparent")
        controls.grid(row=1, column=0, sticky="ew", pady=(12, 0))
        controls.grid_columnconfigure((0, 1, 2), weight=1)

        make_button(
            controls, "▶  Start", self.start_session, GREEN
        ).grid(row=0, column=0, sticky="ew", padx=4)

        self.pause_button = make_button(
            controls, "Ⅱ  Pause", self.toggle_pause
        )
        self.pause_button.grid(row=0, column=1, sticky="ew", padx=4)

        make_button(
            controls, "■  Stop", self.stop_session, PINK
        ).grid(row=0, column=2, sticky="ew", padx=4)

        make_doodle_strip(
            left,
            "You don't have to be perfect. Just take care of yourself. ♡",
        ).grid(row=2, column=0, sticky="ew", pady=(12, 0))

        # Posture card.
        posture_card = make_card(right, "Posture", "🪑", PINK)
        posture_card.grid(
            row=0, column=0, sticky="nsew", padx=(0, 5), pady=(0, 7)
        )

        self.posture_value = ctk.CTkLabel(
            posture_card.body,
            text="Waiting for camera",
            font=("Comic Sans MS", 15, "bold"),
            text_color=INK,
            wraplength=220,
        )
        self.posture_value.pack(anchor="w", pady=5)

        self.posture_detail = ctk.CTkLabel(
            posture_card.body,
            text="Start a session to monitor posture.",
            font=("Comic Sans MS", 12),
            text_color=MUTED,
            wraplength=230,
            justify="left",
        )
        self.posture_detail.pack(anchor="w", pady=3)

        # Eye-tracking card.
        eye_card = make_card(right, "Eye tracking", "👁")
        eye_card.grid(
            row=0, column=1, sticky="nsew", padx=(5, 0), pady=(0, 7)
        )

        self.blink_metric = make_metric(
            eye_card.body, "Blink rate", "-- / min", PINK
        )
        self.blink_metric.pack(fill="x", pady=5)

        self.eye_status = ctk.CTkLabel(
            eye_card.body,
            text="Waiting for camera",
            font=("Comic Sans MS", 12),
            text_color=MUTED,
            wraplength=220,
        )
        self.eye_status.pack(anchor="w", pady=3)

        # Hydration card.
        hydration_card = make_card(right, "Hydration", "🥤")
        hydration_card.grid(
            row=1, column=0, sticky="nsew", padx=(0, 5), pady=(7, 0)
        )

        self.hydration_value = ctk.CTkLabel(
            hydration_card.body,
            text="Reminder not started",
            font=("Comic Sans MS", 13, "bold"),
            text_color=INK,
            wraplength=230,
        )
        self.hydration_value.pack(anchor="w", pady=4)

        self.water_count = ctk.CTkLabel(
            hydration_card.body,
            text="Water logs: 0",
            font=("Comic Sans MS", 12),
            text_color=MUTED,
        )
        self.water_count.pack(anchor="w", pady=3)

        hydration_buttons = ctk.CTkFrame(
            hydration_card.body,
            fg_color="transparent",
        )
        hydration_buttons.pack(fill="x", pady=(7, 0))

        make_button(
            hydration_buttons, "+ Log water", self.log_water, GREEN
        ).pack(fill="x", pady=3)

        make_button(
            hydration_buttons, "Snooze 10 min", self.snooze_water
        ).pack(fill="x", pady=3)

        self.eye_discomfort_button = make_button(
            hydration_buttons, "Eye discomfort",
            self.report_eye_discomfort, PINK
        )
        self.eye_discomfort_button.pack(fill="x", pady=3)

        self.shortcut_help = ctk.CTkLabel(
            hydration_card.body,
            text=(
                "Shortcuts: Ctrl+Alt+W log water, "
                "Ctrl+Alt+S snooze 10 min, Ctrl+Alt+E eye discomfort/feeling better."
            ),
            font=("Comic Sans MS", 10),
            text_color=MUTED,
            wraplength=230,
            justify="left",
        )
        self.shortcut_help.pack(anchor="w", pady=(5, 0))

        # Wellness coach card.
        coach_card = make_card(right, "Wellness coach", "✿")
        coach_card.grid(
            row=1, column=1, sticky="nsew", padx=(5, 0), pady=(7, 0)
        )

        self.coach_text = ctk.CTkLabel(
            coach_card.body,
            text=(
                "Your little wellness notes will appear here.\n\n"
                "Start a session to get suggestions from BioSentry."
            ),
            font=("Comic Sans MS", 13),
            text_color=INK,
            fg_color="#E5EEDC",
            corner_radius=12,
            wraplength=240,
            justify="left",
            padx=12,
            pady=12,
        )
        self.coach_text.pack(fill="x", pady=5)

        self.suggestion_count = ctk.CTkLabel(
            coach_card.body,
            text="A little care goes a long way ♡",
            font=("Comic Sans MS", 12),
            text_color=MUTED,
            wraplength=230,
        )
        self.suggestion_count.pack(anchor="w", pady=5)

        # Dimming status, separate from the AI status.
        self.dimming_status = ctk.CTkLabel(
            coach_card.body,
            text="Screen dimming: off",
            font=("Comic Sans MS", 11),
            text_color=MUTED,
            wraplength=230,
        )
        self.dimming_status.pack(anchor="w", pady=(0, 5))

        self.dimming_toggle_button = make_button(
            coach_card.body,
            "Turn dimming off",
            self.toggle_dimming,
        )
        self.dimming_toggle_button.pack(fill="x", pady=(3, 5))

    # ---------------------------------------------------------
    # Session controls
    # ---------------------------------------------------------

    def start_session(self):
        if self.running:
            return
        if self.worker_thread is not None and self.worker_thread.is_alive():
            self.posture_value.configure(
                text="Finishing the previous camera session. Try again shortly."
            )
            return

        try:
            camera = Camera()
            if not camera.start():
                self.posture_value.configure(
                    text="Camera unavailable. Check camera permissions."
                )
                camera.stop()
                return

            engine = WellnessEngine()

            self.camera = camera
            self.engine = engine
            self.running = True
            self.paused = False
            self._eye_dimming_snoozed = False
            self.eye_discomfort_button.configure(text="Eye discomfort")
            self.frame_count = 0
            self.started_at = time.monotonic()
            self.worker_generation += 1
            generation = self.worker_generation
            self.worker_stop = threading.Event()
            self.worker_pause = threading.Event()
            self._clear_worker_results()
            self.worker_thread = threading.Thread(
                target=self._camera_worker,
                args=(
                    camera, engine, self.worker_stop,
                    self.worker_pause, generation,
                ),
                daemon=True,
                name="BioSentry-Camera",
            )
            self.worker_thread.start()

            self.session_badge.configure(
                text="● SESSION LIVE",
                text_color="#3F7758",
            )
            self.pause_button.configure(text="Ⅱ  Pause")
            self._schedule_update()

        except Exception as exc:
            self.running = False

            if self.camera is not None:
                self.camera.stop()

            self.camera = None
            self.posture_value.configure(text=f"Could not start: {exc}")

    def _schedule_update(self):
        if self.running and not self.paused:
            self.after_id = self.after(30, self._poll_camera_results)

    def _clear_worker_results(self):
        while True:
            try:
                self.worker_results.get_nowait()
            except queue.Empty:
                return

    def _camera_worker(
        self, camera, engine, stop_event, pause_event, generation
    ):
        """Capture and run vision models away from Tk's UI thread."""
        try:
            while not stop_event.is_set():
                if pause_event.is_set():
                    stop_event.wait(0.05)
                    continue

                ok, frame = camera.read()
                if not ok:
                    stop_event.wait(0.03)
                    continue

                result = engine.process(frame)
                try:
                    self.worker_results.put_nowait((generation, result, None))
                except queue.Full:
                    try:
                        self.worker_results.get_nowait()
                    except queue.Empty:
                        pass
                    try:
                        self.worker_results.put_nowait((generation, result, None))
                    except queue.Full:
                        pass

                # Three MediaPipe graphs run per processed frame. A bounded
                # rate keeps inference from starving the desktop UI/renderer.
                stop_event.wait(0.08)
        except Exception as exc:
            try:
                self.worker_results.put_nowait((generation, None, str(exc)))
            except queue.Full:
                pass
        finally:
            camera.stop()
            engine.close()

    def _poll_camera_results(self):
        self.after_id = None

        if not self.running or self.paused:
            return

        latest = None
        while True:
            try:
                item = self.worker_results.get_nowait()
                if item[0] == self.worker_generation:
                    latest = item
            except queue.Empty:
                break

        if latest is not None:
            _, result, error = latest
            if error:
                self.posture_value.configure(text=f"Processing error: {error}")
            elif result is not None:
                self.frame_count += 1
                self._update_metrics(result)
                self._show_frame(result["posture_frame"])
                self._update_session_time()

        self._schedule_update()

    # ---------------------------------------------------------
    # Camera preview and dashboard metrics
    # ---------------------------------------------------------

    def _show_frame(self, frame):
        if frame is None:
            return

        width = max(self.camera_view.winfo_width(), 320)
        height = max(self.camera_view.winfo_height(), 240)

        frame = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
        image = Image.fromarray(frame)
        image.thumbnail((width, height), Image.Resampling.LANCZOS)

        self.last_photo = ImageTk.PhotoImage(image)
        self.camera_view.delete("all")
        self.camera_view.create_image(
            width // 2,
            height // 2,
            image=self.last_photo,
            anchor="center",
        )

    def _update_metrics(self, result):
        posture_status = result.get(
            "posture_status", "Status unavailable"
        )
        posture_metrics = result.get("posture_metrics", {})

        # Send one Windows Action Center toast when the detector confirms a
        # sustained change. The camera worker continues while this window is
        # minimized, and this callback runs on the Tk/UI thread.
        posture_is_bad = (
            posture_metrics.get("is_slouching", False)
            or "SUSTAINED POSTURE CHANGE" in posture_status
        )
        if posture_is_bad and not self._posture_alert_notified:
            reasons = posture_metrics.get("reasons", [])
            detail = ", ".join(reasons[:3]) or "Your posture has shifted from baseline."
            self._show_desktop_notification(
                "Posture change detected",
                f"Take a moment to adjust comfortably. {detail}",
            )
            self._posture_alert_notified = True
        elif posture_status == "POSTURE NEAR BASELINE":
            self._posture_alert_notified = False

        self.posture_value.configure(text=posture_status)

        reasons = posture_metrics.get("reasons", [])

        if reasons:
            detail = "Signals: " + ", ".join(reasons)
        elif posture_status == "HEAD TURNED - POSTURE CHECK PAUSED":
            detail = (
                "Head turn detected. Posture alerts paused temporarily."
            )
        elif posture_status == "REACQUIRING - HOLD POSITION":
            detail = "Tracking was briefly interrupted. Reacquiring landmarks."
        else:
            detail = (
                "Keep sitting comfortably. This is a relative posture estimate."
            )

        self.posture_detail.configure(text=detail)
        self.posture_summary.configure(
            text=f"Posture: {posture_status}",
            fg_color=(
                PINK
                if "SUSTAINED" in posture_status
                else GREEN
                if (
                    "BASELINE" in posture_status
                    or "CALIBRATED" in posture_status
                    or "NEAR BASELINE" in posture_status
                )
                else YELLOW
            ),
        )

        # Eye tracking.
        eye_metrics = result.get("eye_metrics", {})
        blink_rate = eye_metrics.get("blinks_per_minute")
        provisional_blink_rate = eye_metrics.get(
            "blink_rate_estimate_per_minute"
        )

        if blink_rate is not None:
            self.blink_metric.value_label.configure(
                text=f"{blink_rate:.1f} / min"
            )
        elif provisional_blink_rate is not None:
            self.blink_metric.value_label.configure(
                text=f"~{provisional_blink_rate:.1f} / min"
            )
        else:
            self.blink_metric.value_label.configure(text="-- / min")

        if not eye_metrics.get("face_detected", False):
            eye_status_text = "Face not detected"
        elif not eye_metrics.get("calibrated", False):
            eye_status_text = "Calibrating open-eye baseline"
        elif not eye_metrics.get("blink_rate_ready", False):
            seconds = int(eye_metrics.get("tracking_valid_seconds", 0))
            eye_status_text = (
                f"Provisional rate; dimming checks after "
                f"{seconds}/{BLINK_RATE_WINDOW_SECONDS}s tracking"
            )
        elif eye_metrics.get("prolonged_eye_closure", False):
            eye_status_text = "Eyes closed for a while. Take a break."
        elif eye_metrics.get("low_blink_warning", False):
            eye_status_text = "Low blink signal. Consider an eye break."
        else:
            eye_status_text = result.get(
                "eye_status", "Tracking active"
            )

        self.eye_status.configure(text=eye_status_text)

        # Hydration.
        hydration = result.get("hydration", {})
        discomfort_reported = bool(
            hydration.get("eye_discomfort_reported", False)
        )
        self.eye_discomfort_button.configure(
            text="Feeling better" if discomfort_reported else "Eye discomfort"
        )
        auto_eye_signal = bool(
            eye_metrics.get("low_blink_warning", False)
            or eye_metrics.get("prolonged_eye_closure", False)
        )
        if (
            self._eye_dimming_snoozed
            and not auto_eye_signal
            and not discomfort_reported
            and not result.get("should_dim_screen", False)
        ):
            self._eye_dimming_snoozed = False

        hydration_due = bool(hydration.get("due", False))
        if hydration_due and not self._hydration_alert_notified:
            self._show_desktop_notification(
                "Time to drink water",
                "Take a sip if you need one, or log water or snooze in BioSentry.",
            )
            self._hydration_alert_notified = True
        elif not hydration_due:
            self._hydration_alert_notified = False

        self.hydration_value.configure(
            text=hydration.get("status", "Reminder unavailable")
        )
        self.water_count.configure(
            text=f"Water logs: {hydration.get('water_log_count', 0)}"
        )

        # Put the actual AI-generated message first so it is not hidden
        # behind ordinary rule-based suggestions.
        suggestions = list(result.get("suggestions", []))
        suggestions.sort(
            key=lambda item: item.get("type") != "ai_coach"
        )

        if suggestions:
            message = "\n\n".join(
                f"✎ {item.get('message', '')}"
                for item in suggestions[:3]
            )
            if any(item.get("type") == "ai_coach" for item in suggestions):
                source_names = list(dict.fromkeys(
                    source.get("name", "")
                    for source in result.get("ai_sources", [])
                    if source.get("name")
                ))
                if source_names:
                    message += "\n\nGuidance: " + "; ".join(source_names)
            self.coach_text.configure(
                text=message,
                fg_color="#E5EEDC",
            )
        else:
            self.coach_text.configure(
                text=(
                    "You're all caught up. Keep working comfortably, "
                    "and take breaks when you need them. ♡"
                ),
                fg_color="#E5EEDC",
            )

        # Show the current Gemma/Ollama status.
        ai_status = result.get("ai_status", "waiting")

        status_labels = {
            "waiting": "AI coach warming up",
            "generating": "Gemma is thinking...",
            "ready": "Gemma AI coach active",
            "unavailable": "AI offline - rule-based guidance active",
            "stopped": "AI coach stopped",
        }

        ai_error = result.get("ai_error")
        status_text = status_labels.get(ai_status, "AI coach")

        if ai_status == "unavailable" and ai_error:
            status_text += ". Check Ollama."

        self.suggestion_count.configure(
            text=(
                f"{len(suggestions)} suggestion(s) · {status_text}"
            )
        )

        # Adjust display brightness based on the engine signal.
        self._latest_should_dim_screen = bool(
            result.get("should_dim_screen", False)
        )
        self._set_screen_dimming(self._latest_should_dim_screen)

    @staticmethod
    def _show_desktop_notification(title, message):
        """Show a Windows toast without affecting the dashboard loop."""
        if Notification is None:
            return
        try:
            Notification(
                app_id="BioSentry",
                title=title,
                msg=message,
                duration="short",
            ).show()
        except Exception:
            # Notifications may be disabled by Windows or unavailable.
            pass

    def _update_session_time(self):
        if self.started_at is None:
            return

        elapsed = int(time.monotonic() - self.started_at)
        minutes, seconds = divmod(elapsed, 60)
        hours, minutes = divmod(minutes, 60)

        if hours:
            text = f"Session: {hours:02d}:{minutes:02d}:{seconds:02d}"
        else:
            text = f"Session: {minutes:02d}:{seconds:02d}"

        self.session_time_label.configure(text=text)

    # ---------------------------------------------------------
    # Windows display brightness dimming
    # ---------------------------------------------------------

    def toggle_dimming(self):
        """Let the user opt out of or back into all automatic dimming."""
        self.dimming_enabled = not self.dimming_enabled
        self.dimming_toggle_button.configure(
            text=(
                "Turn dimming off"
                if self.dimming_enabled
                else "Turn dimming on"
            )
        )

        if self.dimming_enabled:
            self._set_screen_dimming(self._latest_should_dim_screen)
            if not self.screen_is_dimmed:
                self.dimming_status.configure(text="Screen dimming enabled")
        else:
            self._set_screen_dimming(False)
            self.dimming_status.configure(text="Screen dimming disabled")

    def _set_screen_dimming(self, should_dim):
        """Reduce hardware brightness, with an app-window fallback."""
        if should_dim and (
            not self.dimming_enabled or self._eye_dimming_snoozed
        ):
            should_dim = False

        if should_dim == self.screen_is_dimmed:
            return

        if self.desktop_dimmer is None:
            self.screen_is_dimmed = should_dim
            self.dimming_status.configure(
                text=("Display brightness unavailable" if should_dim
                      else "Display brightness restored")
            )
            return

        try:
            self.desktop_dimmer.set_dimmed(should_dim)
        except Exception:
            self.dimming_status.configure(
                text="Brightness change failed; display may not support software control"
            )
            self.screen_is_dimmed = should_dim
            return

        self.screen_is_dimmed = should_dim

        if should_dim:
            self.dimming_status.configure(
                text="Screen dimming: on · Eye break suggested",
                text_color="#9A6544",
            )
        else:
            self.dimming_status.configure(text="Display brightness restored")

    def _on_root_configure(self, event=None):
        if event is not None and event.widget is not self:
            return
        if (
            not isinstance(self.desktop_dimmer, WindowDimmer)
            or not self.screen_is_dimmed
        ):
            return
        if self._dimmer_sync_job is not None:
            try:
                self.after_cancel(self._dimmer_sync_job)
            except tk.TclError:
                pass
        self._dimmer_sync_job = self.after(35, self._sync_dimmer_geometry)

    def _sync_dimmer_geometry(self):
        self._dimmer_sync_job = None
        if isinstance(self.desktop_dimmer, WindowDimmer):
            self.desktop_dimmer.sync_to_root()

    def _on_root_focus_out(self, _event=None):
        if isinstance(self.desktop_dimmer, WindowDimmer):
            self.desktop_dimmer.hide()

    def _on_root_focus_in(self, _event=None):
        if self.screen_is_dimmed and isinstance(
            self.desktop_dimmer, WindowDimmer
        ):
            self.desktop_dimmer.sync_to_root()

    # ---------------------------------------------------------
    # Hydration and user feedback
    # ---------------------------------------------------------

    def toggle_pause(self):
        if not self.running:
            return

        if not self.paused:
            self.paused = True
            if self.worker_pause is not None:
                self.worker_pause.set()

            if self.after_id is not None:
                self.after_cancel(self.after_id)
                self.after_id = None

            self.engine.set_session_active(False)
            self.pause_button.configure(text="▶  Resume")
            self.session_badge.configure(
                text="Ⅱ SESSION PAUSED",
                text_color="#9A7A32",
            )
        else:
            self.paused = False
            if self.worker_pause is not None:
                self.worker_pause.clear()
            self.engine.set_session_active(True)
            self.pause_button.configure(text="Ⅱ  Pause")
            self.session_badge.configure(
                text="● SESSION LIVE",
                text_color="#3F7758",
            )
            self._schedule_update()

    def log_water(self):
        if self.engine is None:
            self.hydration_value.configure(
                text="Start a session before logging water."
            )
            return

        state = self.engine.log_water()
        self.hydration_value.configure(text=state["status"])
        self.water_count.configure(
            text=f"Water logs: {state['water_log_count']}"
        )

    def snooze_water(self):
        if self.engine is None:
            self.hydration_value.configure(
                text="Start a session before snoozing."
            )
            return

        state = self.engine.snooze_hydration()
        self.hydration_value.configure(text=state["status"])

    def report_thirst(self):
        if self.engine is None:
            self.hydration_value.configure(
                text="Start a session before reporting thirst."
            )
            return

        state = self.engine.report_thirst(True)
        self.hydration_value.configure(
            text="Thirst reported. " + state["status"]
        )

    def report_eye_discomfort(self):
        if self.engine is None:
            self.eye_status.configure(
                text="Start a session before reporting discomfort."
            )
            return

        if self.engine.hydration.user_reports_eye_discomfort:
            self.engine.report_eye_discomfort(False)
            self._eye_dimming_snoozed = True
            self.eye_discomfort_button.configure(text="Eye discomfort")
            self.eye_status.configure(
                text="Feeling better. Display brightness restored."
            )
            self._set_screen_dimming(False)
            return

        self.engine.report_eye_discomfort(True)
        self._eye_dimming_snoozed = False
        self.eye_discomfort_button.configure(text="Feeling better")
        self.eye_status.configure(
            text="Eye discomfort reported. Consider a screen break."
        )
        self._set_screen_dimming(True)

    # ---------------------------------------------------------
    # Stop and cleanup
    # ---------------------------------------------------------

    def stop_session(self):
        if self.after_id is not None:
            try:
                self.after_cancel(self.after_id)
            except tk.TclError:
                pass
            self.after_id = None

        self.running = False
        self._posture_alert_notified = False
        self._hydration_alert_notified = False
        self._latest_should_dim_screen = False
        self._eye_dimming_snoozed = False
        self.eye_discomfort_button.configure(text="Eye discomfort")
        self.paused = False
        self.worker_generation += 1
        if self.worker_stop is not None:
            self.worker_stop.set()
            self.worker_stop = None

        brightness_restored = True
        if self.desktop_dimmer is not None:
            try:
                self.desktop_dimmer.set_dimmed(False)
            except Exception:
                # Close retries restoring the saved display levels.
                try:
                    self.desktop_dimmer.close()
                except Exception:
                    brightness_restored = False
                self.desktop_dimmer = None
        self.screen_is_dimmed = False
        self.dimming_status.configure(
            text=(
                "Screen dimming disabled"
                if not self.dimming_enabled
                else "Display brightness restored"
                if brightness_restored
                else "Could not restore brightness; use the device brightness keys"
            )
        )

        # The worker owns camera and MediaPipe cleanup; do not release them
        # concurrently with an in-flight read or inference call.
        self.camera = None
        self.engine = None

        self.session_badge.configure(
            text="● SESSION STOPPED",
            text_color=MUTED,
        )
        self.posture_value.configure(text="Session stopped")
        self.posture_detail.configure(
            text="Start a new session whenever you're ready."
        )
        self.posture_summary.configure(
            text="Posture: stopped",
            fg_color=YELLOW,
        )
        self.eye_status.configure(text="Tracking stopped")
        self.hydration_value.configure(text="Session stopped")
        self.water_count.configure(text="Water logs: 0")
        self.coach_text.configure(
            text="Your next wellness session is ready when you are. ♡"
        )
        self.suggestion_count.configure(
            text="AI coach ready for the next session"
        )

        self.camera_view.delete("all")
        self.camera_view.create_text(
            max(self.camera_view.winfo_width() // 2, 150),
            max(self.camera_view.winfo_height() // 2, 100),
            text="See you next time! ♡\n\nPress Start to begin again",
            fill=INK,
            font=("Comic Sans MS", 17),
            justify="center",
        )

        self.last_photo = None
        self.started_at = None
        self.session_time_label.configure(text="Session: 00:00")
        self.pause_button.configure(text="Ⅱ  Pause")

    def on_close(self):
        self.stop_session()
        if self.shortcut_manager is not None:
            self.shortcut_manager.close()
            self.shortcut_manager = None
        if self.desktop_dimmer is not None:
            try:
                self.desktop_dimmer.close()
            except Exception:
                pass
            self.desktop_dimmer = None
        self.destroy()

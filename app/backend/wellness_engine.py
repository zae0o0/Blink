
"""Coordinates BioSentry's posture, eye, hydration, and AI features."""

import time

from app.backend.posture import PostureDetector
from app.backend.eye_tracking import EyeTracker
from app.backend.hydration import HydrationReminder
from app.ai.gemma_coach import GemmaCoach
from app.config import (
    BLINK_RATE_WINDOW_SECONDS,
    LOW_BLINK_SUSTAINED_SECONDS,
    LOW_BLINK_THRESHOLD_PER_MINUTE,
)


class WellnessEngine:
    DIMMING_CLEAR_GRACE_SECONDS = 8.0

    def __init__(self, hydration_interval=30 * 60):
        self.posture = PostureDetector()
        self.eyes = EyeTracker()
        self.hydration = HydrationReminder(
            interval_seconds=hydration_interval
        )
        self.gemma = GemmaCoach()

        self.session_started = time.monotonic()

        self.low_blink_since = None
        self.low_blink_seconds = LOW_BLINK_SUSTAINED_SECONDS
        self.low_blink_threshold = LOW_BLINK_THRESHOLD_PER_MINUTE

        self.last_suggestions = []
        self.last_should_dim_screen = False
        self._dim_clear_since = None

    def process(self, frame):
        """Process one frame and return measurements and suggestions."""
        now = time.monotonic()

        posture_frame, posture_status, posture_metrics = (
            self.posture.process(frame.copy())
        )
        eye_frame, eye_status, eye_metrics = (
            self.eyes.process(frame.copy())
        )

        suggestions = []
        session_seconds = now - self.session_started

        # Posture guidance.
        if posture_status in (
            "POSTURE CHANGE DETECTED",
            "SUSTAINED POSTURE CHANGE",
        ):
            suggestions.append({
                "type": "posture",
                "priority": "high",
                "message": (
                    "Your posture differs from your calibrated baseline. "
                    "Try adjusting your sitting position comfortably."
                ),
            })

        # Use eye-comfort signals only when the face is visible and
        # calibration has completed.
        face_detected = eye_metrics.get("face_detected", False)
        eyes_calibrated = eye_metrics.get("calibrated", False)
        tracking_valid_seconds = float(
            eye_metrics.get("tracking_valid_seconds", 0) or 0
        )
        blink_window_ready = (
            tracking_valid_seconds >= BLINK_RATE_WINDOW_SECONDS
        )

        if face_detected and eyes_calibrated:
            # Dimming is driven only by the sustained low blink-rate warning.
            # Prolonged closure remains a coaching signal, not a dim trigger.
            low_blink_warning = bool(
                eye_metrics.get("low_blink_warning", False)
            )

            # Compatibility fallback for an older EyeTracker version.
            if "eye_comfort_signal" not in eye_metrics:
                blink_rate = eye_metrics.get("blinks_per_minute")

                if (
                    blink_window_ready
                    and blink_rate is not None
                    and blink_rate < self.low_blink_threshold
                ):
                    if self.low_blink_since is None:
                        self.low_blink_since = now

                    low_blink_warning = (
                        now - self.low_blink_since
                        >= self.low_blink_seconds
                    )
                else:
                    self.low_blink_since = None
            else:
                self.low_blink_since = None
        else:
            low_blink_warning = False
            self.low_blink_since = None

        user_reported_discomfort = bool(
            self.hydration.user_reports_eye_discomfort
        )

        # Automatic camera-driven dimming requires one full minute of
        # uninterrupted, calibrated tracking. Explicit user feedback is
        # immediate and does not depend on camera measurements.
        auto_eye_discomfort = (
            face_detected
            and eyes_calibrated
            and blink_window_ready
            and low_blink_warning
        )
        discomfort_signal = (
            auto_eye_discomfort or user_reported_discomfort
        )

        # Restore brightness as soon as valid tracking confirms the low-rate
        # signal has cleared. Keep a short grace only during tracking loss.
        if discomfort_signal:
            should_dim_screen = True
            self._dim_clear_since = None
        elif self.last_should_dim_screen and face_detected and eyes_calibrated:
            should_dim_screen = False
            self._dim_clear_since = None
        elif self.last_should_dim_screen:
            if self._dim_clear_since is None:
                self._dim_clear_since = now
            should_dim_screen = (
                now - self._dim_clear_since
                < self.DIMMING_CLEAR_GRACE_SECONDS
            )
        else:
            should_dim_screen = False
            self._dim_clear_since = None

        if should_dim_screen:
            suggestions.append({
                "type": "eye_comfort",
                "priority": "medium",
                "message": (
                    "Consider a short screen break. Look into the distance, "
                    "blink comfortably, and adjust screen glare if needed. "
                    "Webcam signals cannot confirm physical eye dryness."
                ),
            })

        if (
            face_detected
            and eyes_calibrated
            and eye_metrics.get("prolonged_eye_closure", False)
        ):
            suggestions.append({
                "type": "eye_comfort",
                "priority": "medium",
                "message": (
                    "Your eyes stayed closed for a while. Take a comfortable "
                    "break if you need one."
                ),
            })

        if self.hydration.user_reports_thirst:
            suggestions.append({
                "type": "hydration",
                "priority": "medium",
                "message": (
                    "You reported thirst. Consider drinking water if "
                    "appropriate for you."
                ),
            })

        hydration_state = self.hydration.check()

        if hydration_state["due"]:
            suggestions.append({
                "type": "hydration_reminder",
                "priority": "medium",
                "message": (
                    "Your scheduled hydration check-in is due. "
                    "Log water if you have had some, or snooze the reminder."
                ),
            })

        # Send structured measurements to Gemma asynchronously.
        # This method returns immediately; camera processing does not wait
        # for the language model to finish generating.
        coach_signals = []
        if "SUSTAINED" in posture_status:
            coach_signals.append("posture_sustained_change")
        elif "POSTURE CHANGE" in posture_status:
            coach_signals.append("posture_change")
        elif "HEAD TURNED" in posture_status:
            coach_signals.append("head_turned")

        if eye_metrics.get("low_blink_warning", False):
            coach_signals.append("low_blink_warning")
        if eye_metrics.get("prolonged_eye_closure", False):
            coach_signals.append("prolonged_eye_closure")
        if user_reported_discomfort:
            coach_signals.append("eye_discomfort_reported")
        if self.hydration.user_reports_thirst:
            coach_signals.append("thirst_reported")
        if hydration_state.get("due"):
            coach_signals.append("hydration_reminder_due")

        if not face_detected:
            coach_signals.append("tracking_unavailable")
        elif not eyes_calibrated:
            coach_signals.append("camera_calibrating")
        elif not coach_signals and posture_metrics.get("calibrated"):
            coach_signals.append("steady_session")

        ai_context = {
            "session_minutes": int(session_seconds // 60),
            "signals": coach_signals,
            "posture_status": posture_status,
            "posture_reasons": posture_metrics.get("reasons", []),
            "face_detected": bool(face_detected),
            "eyes_calibrated": bool(eyes_calibrated),
            "blink_rate_per_minute": eye_metrics.get(
                "blinks_per_minute"
            ),
            "blink_tracking_seconds": eye_metrics.get(
                "tracking_valid_seconds", 0
            ),
            "low_blink_threshold_per_minute": (
                LOW_BLINK_THRESHOLD_PER_MINUTE
            ),
            "eye_closed": bool(eye_metrics.get("eye_closed", False)),
            "low_blink_warning": bool(
                eye_metrics.get("low_blink_warning", False)
            ),
            "prolonged_eye_closure": bool(
                eye_metrics.get("prolonged_eye_closure", False)
            ),
            "user_reported_eye_discomfort": user_reported_discomfort,
            "user_reported_thirst": bool(
                self.hydration.user_reports_thirst
            ),
            "water_log_count": hydration_state.get(
                "water_log_count", 0
            ),
            "hydration_status": hydration_state.get("status", "unknown"),
        }

        self.gemma.request_suggestion(ai_context)
        ai_suggestion = self.gemma.get_latest_suggestion()
        ai_sources = self.gemma.get_latest_sources()

        if ai_suggestion:
            suggestions.append({
                "type": "ai_coach",
                "priority": "normal",
                "message": ai_suggestion,
            })

        self.last_suggestions = suggestions
        self.last_should_dim_screen = should_dim_screen

        return {
            "posture_frame": posture_frame,
            "eye_frame": eye_frame,
            "posture_status": posture_status,
            "eye_status": eye_status,
            "posture_metrics": posture_metrics,
            "eye_metrics": eye_metrics,
            "hydration": hydration_state,
            "suggestions": suggestions,
            "should_dim_screen": should_dim_screen,
            "ai_suggestion": ai_suggestion,
            "ai_sources": ai_sources,
            "ai_status": self.gemma.get_status(),
            "ai_error": self.gemma.get_last_error(),
            "session_seconds": int(session_seconds),
        }

    def log_water(self):
        return self.hydration.log_water()

    def snooze_hydration(self, seconds=None):
        return self.hydration.snooze(seconds=seconds)

    def dismiss_hydration(self):
        return self.hydration.dismiss()

    def report_thirst(self, thirsty=True):
        return self.hydration.set_feedback(thirsty=thirsty)

    def report_eye_discomfort(self, uncomfortable=True):
        return self.hydration.set_feedback(
            eye_discomfort=uncomfortable
        )

    def set_session_active(self, active):
        return self.hydration.set_session_active(active)

    def close(self):
        self.gemma.close()
        self.posture.close()
        self.eyes.close()

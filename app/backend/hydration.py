
"""Adaptive hydration reminders for BioSentry.

Uses user-reported water intake and feedback.
It does not claim to measure hydration or dryness using a webcam.
"""

import time


class HydrationReminder:
    def __init__(
        self,
        interval_seconds=30 * 60,
        snooze_seconds=10 * 60,
        minimum_interval_seconds= 60,
        maximum_interval_seconds=60 * 60,
    ):
        if interval_seconds <= 0:
            raise ValueError("interval_seconds must be positive")
        if snooze_seconds <= 0:
            raise ValueError("snooze_seconds must be positive")
        if minimum_interval_seconds <= 0:
            raise ValueError("minimum_interval_seconds must be positive")
        if maximum_interval_seconds < minimum_interval_seconds:
            raise ValueError(
                "maximum_interval_seconds must be >= minimum_interval_seconds"
            )

        self.base_interval = interval_seconds
        self.snooze_seconds = snooze_seconds
        self.minimum_interval = minimum_interval_seconds
        self.maximum_interval = maximum_interval_seconds

        self.last_water_time = time.monotonic()
        self.last_reminder_time = None
        self.snoozed_until = None
        self.reminder_count = 0
        self.water_log_count = 0

        self.user_reports_thirst = False
        self.user_reports_eye_discomfort = False
        self.session_active = True
        self.last_action = "session_started"

    def log_water(self):
        """Record water intake and schedule the next reminder."""
        now = time.monotonic()
        self.last_water_time = now
        self.snoozed_until = None
        self.last_reminder_time = None
        self.water_log_count += 1
        self.user_reports_thirst = False
        self.last_action = "water_logged"

        return self.check()

    def snooze(self, seconds=None):
        """Delay the current reminder without recording water intake."""
        delay = self.snooze_seconds if seconds is None else seconds
        if delay <= 0:
            raise ValueError("Snooze duration must be positive")

        self.snoozed_until = time.monotonic() + delay
        self.last_reminder_time = None
        self.last_action = "reminder_snoozed"
        return self.check()

    def dismiss(self):
        """Dismiss the current alert without claiming water was consumed."""
        self.last_reminder_time = time.monotonic()
        self.snoozed_until = None
        self.reminder_count += 1
        self.last_action = "reminder_dismissed"
        return self.check()

    def set_feedback(self, thirsty=None, eye_discomfort=None):
        """Store self-reported symptoms; these are not webcam diagnoses."""
        if thirsty is not None:
            self.user_reports_thirst = bool(thirsty)
        if eye_discomfort is not None:
            self.user_reports_eye_discomfort = bool(eye_discomfort)

        self.last_action = "feedback_updated"
        return self.check()

    def set_session_active(self, active):
        """Pause reminders while the user is not in an active desk session."""
        self.session_active = bool(active)
        self.last_action = "session_resumed" if active else "session_paused"
        return self.check()

    def _effective_interval(self):
        interval = self.base_interval
        reason = "Your usual hydration reminder interval."

        if self.user_reports_thirst:
            interval = min(interval, self.minimum_interval)
            reason = (
                "You reported feeling thirsty, "
                "so the next check-in is sooner."
            )

        if self.user_reports_eye_discomfort:
            interval = min(interval, 60)
            reason = (
                "You reported eye discomfort. "
                "A sooner eye-comfort check-in is scheduled."
            )

        interval = max(
            self.minimum_interval,
            min(interval, self.maximum_interval),
        )

        return interval, reason

    def check(self):
        """Return current reminder state for the dashboard."""
        now = time.monotonic()
        elapsed = max(0, int(now - self.last_water_time))
        interval, reason = self._effective_interval()

        if not self.session_active:
            due = False
            status = "Session paused"
            next_in = None
        elif self.snoozed_until is not None and now < self.snoozed_until:
            due = False
            status = "Reminder snoozed"
            next_in = max(0, int(self.snoozed_until - now))
        else:
            # Expired snoozes no longer block the normal reminder.
            if self.snoozed_until is not None:
                self.snoozed_until = None

            # A dismissed alert starts a new reminder interval.
            reference_time = (
                self.last_reminder_time
                if self.last_reminder_time is not None
                else self.last_water_time
            )
            time_since_reference = now - reference_time
            due = time_since_reference >= interval

            if due:
                status = "Hydration check-in due"
                next_in = 0
            else:
                status = "Hydration reminder scheduled"
                next_in = max(0, int(interval - time_since_reference))

        return {
            "due": due,
            "status": status,
            "elapsed_since_water_seconds": elapsed,
            "interval_seconds": int(interval),
            "next_reminder_in_seconds": next_in,
            "reminder_count": self.reminder_count,
            "water_log_count": self.water_log_count,
            "thirst_reported": self.user_reports_thirst,
            "eye_discomfort_reported": self.user_reports_eye_discomfort,
            "session_active": self.session_active,
            "reason": reason,
            "last_action": self.last_action,
        }

    def reset(self):
        """Start a fresh reminder session."""
        self.last_water_time = time.monotonic()
        self.last_reminder_time = None
        self.snoozed_until = None
        self.reminder_count = 0
        self.water_log_count = 0
        self.user_reports_thirst = False
        self.user_reports_eye_discomfort = False
        self.session_active = True
        self.last_action = "session_reset"

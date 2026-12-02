
import time
import unittest

from app.backend.hydration import HydrationReminder


class TestHydrationReminder(unittest.TestCase):
    def test_water_log_resets_schedule(self):
        reminder = HydrationReminder(
            interval_seconds=60,
            minimum_interval_seconds=10,
            maximum_interval_seconds=120,
        )
        reminder.last_water_time = time.monotonic() - 100

        self.assertTrue(reminder.check()["due"])

        state = reminder.log_water()
        self.assertFalse(state["due"])
        self.assertEqual(state["water_log_count"], 1)
        self.assertEqual(state["last_action"], "water_logged")

    def test_thirst_shortens_interval(self):
        reminder = HydrationReminder(
            interval_seconds=60,
            minimum_interval_seconds=10,
            maximum_interval_seconds=120,
        )

        reminder.set_feedback(thirsty=True)
        state = reminder.check()

        self.assertEqual(state["interval_seconds"], 10)
        self.assertTrue(state["thirst_reported"])

    def test_snooze_does_not_log_water(self):
        reminder = HydrationReminder(
            interval_seconds=60,
            snooze_seconds=20,
            minimum_interval_seconds=10,
            maximum_interval_seconds=120,
        )

        state = reminder.snooze()
        self.assertFalse(state["due"])
        self.assertEqual(state["water_log_count"], 0)
        self.assertEqual(state["last_action"], "reminder_snoozed")

    def test_dismiss_does_not_log_water(self):
        reminder = HydrationReminder(interval_seconds=60)

        state = reminder.dismiss()

        self.assertEqual(state["reminder_count"], 1)
        self.assertEqual(state["water_log_count"], 0)
        self.assertEqual(state["last_action"], "reminder_dismissed")

    def test_paused_session_has_no_reminder(self):
        reminder = HydrationReminder(interval_seconds=1)
        reminder.last_water_time = time.monotonic() - 5
        reminder.set_session_active(False)

        state = reminder.check()

        self.assertFalse(state["due"])
        self.assertEqual(state["status"], "Session paused")

    def test_eye_discomfort_is_tracked_separately(self):
        reminder = HydrationReminder(interval_seconds=60)
        reminder.set_feedback(eye_discomfort=True)

        state = reminder.check()

        self.assertTrue(state["eye_discomfort_reported"])
        self.assertEqual(state["interval_seconds"], 60)


if __name__ == "__main__":
    unittest.main()

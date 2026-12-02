
"""Adaptive blink and eye-comfort tracking for BioSentry.

Webcam measurements can suggest when a screen break may help.
They cannot directly detect or diagnose physical eye dryness.
"""

import time
from collections import deque

import cv2
import mediapipe as mp
import numpy as np
from app.config import (
    BLINK_RATE_WINDOW_SECONDS,
    LOW_BLINK_SUSTAINED_SECONDS,
    LOW_BLINK_THRESHOLD_PER_MINUTE,
    PROLONGED_EYE_CLOSURE_SECONDS,
)


class EyeTracker:
    LEFT_EYE = [362, 385, 387, 263, 373, 380]
    RIGHT_EYE = [33, 160, 158, 133, 153, 144]

    # Calibration and blink detection.
    CALIBRATION_SECONDS = 2.5
    # Ignore very short landmark jitter; typical spontaneous blinks last
    # roughly a third of a second overall.
    MIN_BLINK_DURATION = 0.08
    MAX_BLINK_DURATION = 0.6
    RATE_WINDOW_SECONDS = BLINK_RATE_WINDOW_SECONDS

    # Eye-comfort signals.
    # These are configurable heuristics, not medical thresholds.
    LOW_BLINK_THRESHOLD = LOW_BLINK_THRESHOLD_PER_MINUTE
    LOW_BLINK_DURATION = LOW_BLINK_SUSTAINED_SECONDS
    PROLONGED_CLOSURE_SECONDS = PROLONGED_EYE_CLOSURE_SECONDS

    def __init__(self):
        self.face_mesh = mp.solutions.face_mesh.FaceMesh(
            max_num_faces=1,
            refine_landmarks=True,
            min_detection_confidence=0.5,
            min_tracking_confidence=0.5,
        )

        self.calibration_start = time.monotonic()
        self.calibration_samples = []
        self.open_ear = None

        self.closed_threshold = None
        self.open_threshold = None

        self.eye_closed = False
        self.closed_start = None
        self.last_blink_time = 0.0

        self.blink_times = deque()
        self.blink_count = 0

        # Exponential smoothing helps reduce landmark jitter.
        self.smoothed_ear = None
        self.alpha = 0.65

        # State for a sustained low-blink signal.
        self.low_blink_since = None
        self.low_blink_warning = False
        self.tracking_valid_since = None

    @staticmethod
    def _ear(points):
        """Calculate eye aspect ratio from six eye landmarks."""
        vertical_1 = np.linalg.norm(points[1] - points[5])
        vertical_2 = np.linalg.norm(points[2] - points[4])
        horizontal = np.linalg.norm(points[0] - points[3])

        if horizontal < 1e-6:
            return None

        return float(
            (vertical_1 + vertical_2) / (2.0 * horizontal)
        )

    def _update_calibration(self, ear, now):
        """Learn the user's approximate open-eye aspect ratio."""
        elapsed = now - self.calibration_start

        if ear > 0.12:
            self.calibration_samples.append(ear)

        if elapsed < self.CALIBRATION_SECONDS:
            return False

        if len(self.calibration_samples) < 10:
            # Try again if the face or eyes were difficult to track.
            self.calibration_start = now
            self.calibration_samples.clear()
            return False

        self.open_ear = float(
            np.percentile(self.calibration_samples, 75)
        )

        self.closed_threshold = self.open_ear * 0.72
        self.open_threshold = self.open_ear * 0.84

        return True

    def _empty_metrics(self):
        """Return safe defaults when eye measurements are unavailable."""
        return {
            "ear": None,
            "left_ear": None,
            "right_ear": None,
            "blink_count": self.blink_count,
            "blinks_per_minute": None,
            "blink_rate_estimate_per_minute": None,
            "face_detected": False,
            "calibrated": self.open_ear is not None,
            "eye_closed": False,
            "low_blink_warning": False,
            "prolonged_eye_closure": False,
            "eye_comfort_signal": False,
            "tracking_valid_seconds": 0.0,
            "open_ear": (
                round(self.open_ear, 3)
                if self.open_ear is not None else None
            ),
        }

    def process(self, frame):
        """Return annotated frame, status, and eye-tracking metrics."""
        now = time.monotonic()
        height, width = frame.shape[:2]

        rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
        results = self.face_mesh.process(rgb)

        # Keep only blink timestamps from the rolling 60-second window.
        while (
            self.blink_times
            and now - self.blink_times[0] > self.RATE_WINDOW_SECONDS
        ):
            self.blink_times.popleft()

        metrics = self._empty_metrics()

        if not results.multi_face_landmarks:
            # Missing tracking is not evidence of dry eyes.
            self.eye_closed = False
            self.closed_start = None
            self.smoothed_ear = None
            self.low_blink_since = None
            self.low_blink_warning = False
            self.tracking_valid_since = None
            self.blink_times.clear()

            status = "FACE NOT DETECTED"
            self._draw_status(frame, status, (0, 165, 255))
            return frame, status, metrics

        face = results.multi_face_landmarks[0].landmark

        def get_points(indices):
            return np.array(
                [
                    [face[i].x * width, face[i].y * height]
                    for i in indices
                ],
                dtype=np.float32,
            )

        left_ear = self._ear(get_points(self.LEFT_EYE))
        right_ear = self._ear(get_points(self.RIGHT_EYE))

        if left_ear is None or right_ear is None:
            self.eye_closed = False
            self.closed_start = None
            self.smoothed_ear = None
            self.low_blink_since = None
            self.low_blink_warning = False
            self.tracking_valid_since = None
            self.blink_times.clear()

            status = "EYE LANDMARKS UNAVAILABLE"
            self._draw_status(frame, status, (0, 165, 255))
            return frame, status, metrics

        # Average both eyes to reduce individual landmark noise.
        raw_ear = (left_ear + right_ear) / 2.0

        if self.smoothed_ear is None:
            self.smoothed_ear = raw_ear
        else:
            self.smoothed_ear = (
                self.alpha * raw_ear
                + (1.0 - self.alpha) * self.smoothed_ear
            )

        ear = self.smoothed_ear

        metrics.update({
            "ear": round(ear, 3),
            "left_ear": round(left_ear, 3),
            "right_ear": round(right_ear, 3),
            "face_detected": True,
        })

        # Calibrate before evaluating blink and eye-comfort signals.
        if self.open_ear is None:
            self.tracking_valid_since = None
            calibrated = self._update_calibration(raw_ear, now)

            if calibrated:
                status = "CALIBRATED - BLINK NORMALLY"
            else:
                status = "CALIBRATING - LOOK AT CAMERA, EYES OPEN"

            metrics["calibrated"] = self.open_ear is not None
            metrics["open_ear"] = (
                round(self.open_ear, 3)
                if self.open_ear is not None else None
            )

            self._draw_status(frame, status, (0, 200, 0))
            return frame, status, metrics

        # A per-minute blink estimate is not meaningful until the eyes have
        # been tracked continuously for a complete rolling measurement window.
        if self.tracking_valid_since is None:
            self.tracking_valid_since = now
        tracking_valid_seconds = now - self.tracking_valid_since

        # Hysteresis avoids repeated open/closed toggles near a threshold.
        if not self.eye_closed and ear < self.closed_threshold:
            self.eye_closed = True
            self.closed_start = now

        elif self.eye_closed and ear > self.open_threshold:
            duration = (
                now - self.closed_start
                if self.closed_start is not None else 0.0
            )

            # Count a blink once, when the eyes reopen.
            if (
                self.MIN_BLINK_DURATION <= duration
                <= self.MAX_BLINK_DURATION
                and now - self.last_blink_time >= 0.08
            ):
                self.blink_count += 1
                self.blink_times.append(now)
                self.last_blink_time = now

            self.eye_closed = False
            self.closed_start = None

        blink_rate = len(self.blink_times)

        # A low rolling blink count is meaningful only after the
        # tracking signal has remained valid for a sustained interval.
        measurement_window_ready = (
            tracking_valid_seconds >= self.RATE_WINDOW_SECONDS
        )
        estimate_window_seconds = min(
            tracking_valid_seconds,
            self.RATE_WINDOW_SECONDS,
        )
        blink_rate_estimate = (
            blink_rate * 60.0 / estimate_window_seconds
            if estimate_window_seconds > 0
            else None
        )
        if not measurement_window_ready:
            self.low_blink_since = None
            self.low_blink_warning = False
        elif self.low_blink_warning:
            # Once triggered below 6/min, hold at exactly 6 and clear only
            # after the measured rate rises above 6/min.
            if blink_rate > self.LOW_BLINK_THRESHOLD:
                self.low_blink_since = None
                self.low_blink_warning = False
        elif blink_rate < self.LOW_BLINK_THRESHOLD:
            if self.low_blink_since is None:
                self.low_blink_since = now
            if now - self.low_blink_since >= self.LOW_BLINK_DURATION:
                self.low_blink_warning = True
        else:
            self.low_blink_since = None
            self.low_blink_warning = False

        prolonged_closure = (
            self.eye_closed
            and self.closed_start is not None
            and now - self.closed_start
            >= self.PROLONGED_CLOSURE_SECONDS
        )

        # A suggestion signal only. The camera cannot verify eye dryness.
        eye_comfort_signal = (
            self.low_blink_warning or prolonged_closure
        )

        status = (
            "EYES CLOSED"
            if self.eye_closed
            else "EYE BREAK SUGGESTED"
            if eye_comfort_signal
            else "EYE TRACKING ACTIVE"
        )

        metrics.update({
            "blink_count": self.blink_count,
            "blinks_per_minute": (
                blink_rate if measurement_window_ready else None
            ),
            "blink_rate_estimate_per_minute": (
                None if measurement_window_ready else blink_rate_estimate
            ),
            "blink_rate_ready": measurement_window_ready,
            "calibrated": True,
            "eye_closed": self.eye_closed,
            "low_blink_warning": self.low_blink_warning,
            "prolonged_eye_closure": prolonged_closure,
            "eye_comfort_signal": eye_comfort_signal,
            "tracking_valid_seconds": round(tracking_valid_seconds, 1),
            "open_ear": round(self.open_ear, 3),
            "closed_threshold": round(self.closed_threshold, 3),
            "open_threshold": round(self.open_threshold, 3),
        })

        status_color = (
            (0, 165, 255)
            if eye_comfort_signal
            else (0, 200, 0)
        )
        self._draw_status(frame, status, status_color)

        cv2.putText(
            frame,
            f"EAR: {ear:.3f} | L: {left_ear:.3f} | R: {right_ear:.3f}",
            (10, 72),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.48,
            (255, 255, 255),
            1,
            cv2.LINE_AA,
        )

        if measurement_window_ready:
            rate_label = f"{blink_rate}/min"
        elif blink_rate_estimate is not None:
            rate_label = f"~{blink_rate_estimate:.1f}/min provisional"
        else:
            rate_label = "measuring"
        cv2.putText(
            frame,
            f"Blinks: {self.blink_count} | Rate: {rate_label}",
            (10, 98),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.55,
            (255, 255, 255),
            1,
            cv2.LINE_AA,
        )

        if eye_comfort_signal:
            cv2.putText(
                frame,
                "Consider a short screen break",
                (10, 124),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.48,
                (0, 200, 255),
                1,
                cv2.LINE_AA,
            )

        return frame, status, metrics

    @staticmethod
    def _draw_status(frame, message, color):
        """Draw the tracking status at the top of the preview."""
        cv2.rectangle(
            frame,
            (0, 0),
            (frame.shape[1], 42),
            (30, 30, 30),
            -1,
        )

        cv2.putText(
            frame,
            message,
            (10, 28),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.58,
            color,
            2,
            cv2.LINE_AA,
        )

    def close(self):
        """Release MediaPipe resources."""
        self.face_mesh.close()

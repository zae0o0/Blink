
"""Stable laptop-webcam posture-change detector for BioSentry.

Uses facial head-pose estimation and shoulder landmarks.
Measures relative changes from a calibrated sitting position.
This is not a medical or clinically validated posture assessment.
"""

import time
from collections import deque

import cv2
import mediapipe as mp
import numpy as np

from app.config import POSTURE_CALIBRATION_SECONDS, POSTURE_ALERT_SECONDS


class PostureDetector:
    VISIBILITY_THRESHOLD = 0.45
    SMOOTHING_WINDOW = 7

    HEAD_PITCH_THRESHOLD = 12.0
    HEAD_ROLL_THRESHOLD = 12.0
    HEAD_YAW_IGNORE_THRESHOLD = 18.0
    SHOULDER_TILT_THRESHOLD = 10.0
    HEAD_SHIFT_THRESHOLD = 0.20
    HEAD_GAP_THRESHOLD = 0.12

    # Tolerate brief tracking failures without immediately clearing state.
    TRACKING_LOSS_GRACE_SECONDS = 0.7

    FACE_IDS = [1, 152, 33, 263, 61, 291]

    MODEL_POINTS = np.array(
        [
            (0.0, 0.0, 0.0),
            (0.0, -63.6, -12.5),
            (-43.3, 32.7, -26.0),
            (43.3, 32.7, -26.0),
            (-28.9, -28.9, -24.1),
            (28.9, -28.9, -24.1),
        ],
        dtype=np.float64,
    )

    def __init__(self):
        self.pose = mp.solutions.pose.Pose(
            static_image_mode=False,
            model_complexity=0,
            smooth_landmarks=True,
            min_detection_confidence=0.5,
            min_tracking_confidence=0.6,
        )

        self.face_mesh = mp.solutions.face_mesh.FaceMesh(
            max_num_faces=1,
            refine_landmarks=False,
            min_detection_confidence=0.5,
            min_tracking_confidence=0.6,
        )

        self.history = deque(maxlen=self.SMOOTHING_WINDOW)
        self.baseline_samples = []
        self.baseline = None

        self.calibration_start = None
        self.alert_start = None
        self.last_valid_measurement_time = None
        self.is_slouching = False
        self.last_reasons = []
        self.last_status = "SIT COMFORTABLY - CALIBRATING"

    @staticmethod
    def _angle_delta(current, baseline):
        """Return the smallest signed angular difference."""
        return (current - baseline + 180.0) % 360.0 - 180.0

    @staticmethod
    def _median(values):
        return float(np.median(values))

    def _estimate_head_pose(self, frame, face_results):
        if not face_results.multi_face_landmarks:
            return None

        height, width = frame.shape[:2]
        face = face_results.multi_face_landmarks[0].landmark

        image_points = np.array(
            [
                (face[index].x * width, face[index].y * height)
                for index in self.FACE_IDS
            ],
            dtype=np.float64,
        )

        focal_length = float(width)
        camera_matrix = np.array(
            [
                [focal_length, 0.0, width / 2.0],
                [0.0, focal_length, height / 2.0],
                [0.0, 0.0, 1.0],
            ],
            dtype=np.float64,
        )
        distortion = np.zeros((4, 1), dtype=np.float64)

        try:
            success, rotation_vector, _ = cv2.solvePnP(
                self.MODEL_POINTS,
                image_points,
                camera_matrix,
                distortion,
                flags=cv2.SOLVEPNP_ITERATIVE,
            )

            if not success:
                return None

            rotation_matrix, _ = cv2.Rodrigues(rotation_vector)
            angles, *_ = cv2.RQDecomp3x3(rotation_matrix)
            pitch, yaw, roll = [float(value) for value in angles]

            return {
                "head_pitch": pitch,
                "head_yaw": yaw,
                "head_roll": roll,
            }
        except cv2.error:
            return None

    def _measure(self, frame, pose_landmarks, face_results):
        ids = mp.solutions.pose.PoseLandmark
        landmarks = pose_landmarks.landmark

        nose = landmarks[ids.NOSE]
        left_shoulder = landmarks[ids.LEFT_SHOULDER]
        right_shoulder = landmarks[ids.RIGHT_SHOULDER]

        if min(
            nose.visibility,
            left_shoulder.visibility,
            right_shoulder.visibility,
        ) < self.VISIBILITY_THRESHOLD:
            return None

        shoulder_width = abs(left_shoulder.x - right_shoulder.x)
        if shoulder_width < 0.04:
            return None

        shoulder_mid_x = (
            left_shoulder.x + right_shoulder.x
        ) / 2.0
        shoulder_mid_y = (
            left_shoulder.y + right_shoulder.y
        ) / 2.0

        head_shift = (
            nose.x - shoulder_mid_x
        ) / shoulder_width

        head_gap = (
            shoulder_mid_y - nose.y
        ) / shoulder_width

        shoulder_tilt = np.degrees(
            np.arctan2(
                right_shoulder.y - left_shoulder.y,
                right_shoulder.x - left_shoulder.x,
            )
        )

        head_pose = self._estimate_head_pose(frame, face_results)
        if head_pose is None:
            return None

        return {
            **head_pose,
            "head_shift": float(head_shift),
            "head_gap": float(head_gap),
            "shoulder_tilt": float(shoulder_tilt),
        }

    def _tracking_lost(self, frame, now, message):
        """Handle brief tracking loss without flickering the status."""
        if self.last_valid_measurement_time is None:
            self.alert_start = None
            self.is_slouching = False
            self.history.clear()
            self.last_status = message
        elif (
            now - self.last_valid_measurement_time
            > self.TRACKING_LOSS_GRACE_SECONDS
        ):
            self.alert_start = None
            self.is_slouching = False
            self.history.clear()
            self.last_reasons = []
            self.last_status = message

        # During a brief loss, keep the last known state but label it
        # as temporarily uncertain rather than claiming fresh detection.
        if (
            self.last_valid_measurement_time is not None
            and now - self.last_valid_measurement_time
            <= self.TRACKING_LOSS_GRACE_SECONDS
        ):
            status = "REACQUIRING - HOLD POSITION"
        else:
            status = message

        metrics = {
            "calibrated": self.baseline is not None,
            "is_slouching": self.is_slouching,
            "reasons": list(self.last_reasons),
            "tracking_valid": False,
        }

        self._draw_status(frame, status, (0, 165, 255))
        return frame, status, metrics

    def process(self, frame):
        now = time.monotonic()
        rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)

        # Each model processes the frame once per posture update.
        pose_results = self.pose.process(rgb)
        face_results = self.face_mesh.process(rgb)

        if not pose_results.pose_landmarks:
            return self._tracking_lost(
                frame, now, "SHOW FACE AND SHOULDERS"
            )

        measured = self._measure(
            frame,
            pose_results.pose_landmarks,
            face_results,
        )

        if measured is None:
            return self._tracking_lost(
                frame, now, "POSITION FACE AND SHOULDERS CLEARLY"
            )

        self.last_valid_measurement_time = now
        self.history.append(measured)

        current = {
            key: self._median(
                [sample[key] for sample in self.history]
            )
            for key in measured
        }

        if self.calibration_start is None:
            self.calibration_start = now

        if self.baseline is None:
            self.baseline_samples.append(current.copy())
            elapsed = now - self.calibration_start

            if (
                elapsed >= POSTURE_CALIBRATION_SECONDS
                and len(self.baseline_samples) >= 10
            ):
                self.baseline = {
                    key: self._median(
                        [sample[key] for sample in self.baseline_samples]
                    )
                    for key in current
                }
                status = "CALIBRATED - MONITORING"
            else:
                remaining = max(
                    0,
                    int(POSTURE_CALIBRATION_SECONDS - elapsed) + 1,
                )
                status = f"SIT COMFORTABLY - CALIBRATING {remaining}s"

            self.last_status = status

            metrics = {
                "calibrated": self.baseline is not None,
                "is_slouching": False,
                "reasons": [],
                "tracking_valid": True,
                "calibration_samples": len(self.baseline_samples),
            }

            self._draw_status(frame, status, (0, 200, 0))
            return frame, status, metrics

        differences = {
            key: (
                self._angle_delta(current[key], self.baseline[key])
                if key in (
                    "head_pitch",
                    "head_yaw",
                    "head_roll",
                    "shoulder_tilt",
                )
                else current[key] - self.baseline[key]
            )
            for key in current
        }

        # Head turns distort facial geometry, so pause classification.
        yaw_change = abs(differences["head_yaw"])
        if yaw_change >= self.HEAD_YAW_IGNORE_THRESHOLD:
            self.alert_start = None
            self.is_slouching = False
            self.last_reasons = []

            status = "HEAD TURNED - POSTURE CHECK PAUSED"
            self.last_status = status

            metrics = {
                "calibrated": True,
                "is_slouching": False,
                "reasons": [],
                "tracking_valid": True,
                "head_yaw_change_degrees": round(
                    differences["head_yaw"], 1
                ),
                "differences": {
                    key: round(value, 2)
                    for key, value in differences.items()
                },
            }

            self._draw_status(frame, status, (0, 165, 255))
            return frame, status, metrics

        reasons = []

        if abs(differences["head_pitch"]) >= self.HEAD_PITCH_THRESHOLD:
            reasons.append("head pitch changed")

        if abs(differences["head_roll"]) >= self.HEAD_ROLL_THRESHOLD:
            reasons.append("head tilt changed")

        if abs(differences["shoulder_tilt"]) >= self.SHOULDER_TILT_THRESHOLD:
            reasons.append("shoulder alignment changed")

        if abs(differences["head_shift"]) >= self.HEAD_SHIFT_THRESHOLD:
            reasons.append("head shifted sideways")

        if abs(differences["head_gap"]) >= self.HEAD_GAP_THRESHOLD:
            reasons.append("head-to-shoulder position changed")

        # Only alert after the change remains present long enough.
        if reasons:
            if self.alert_start is None:
                self.alert_start = now

            elapsed = now - self.alert_start

            if elapsed >= POSTURE_ALERT_SECONDS:
                self.is_slouching = True
                status = "SUSTAINED POSTURE CHANGE"
            else:
                self.is_slouching = False
                status = f"POSTURE CHANGE - {elapsed:.1f}s"
        else:
            self.alert_start = None
            self.is_slouching = False
            status = "POSTURE NEAR BASELINE"

        self.last_reasons = reasons
        self.last_status = status

        metrics = {
            "calibrated": True,
            "is_slouching": self.is_slouching,
            "reasons": reasons,
            "tracking_valid": True,
            "head_pitch_degrees": round(current["head_pitch"], 1),
            "head_roll_degrees": round(current["head_roll"], 1),
            "shoulder_tilt_degrees": round(current["shoulder_tilt"], 1),
            "head_shift": round(current["head_shift"], 3),
            "head_gap": round(current["head_gap"], 3),
            "differences": {
                key: round(value, 2)
                for key, value in differences.items()
            },
        }

        color = (0, 0, 255) if self.is_slouching else (0, 200, 0)
        self._draw_status(frame, status, color)

        cv2.putText(
            frame,
            f"Head pitch: {current['head_pitch']:.1f} deg | "
            f"Head roll: {current['head_roll']:.1f} deg",
            (10, 75),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.45,
            (255, 255, 255),
            1,
            cv2.LINE_AA,
        )

        cv2.putText(
            frame,
            f"Shoulder tilt: {current['shoulder_tilt']:.1f} deg | "
            f"Head gap: {current['head_gap']:.2f}",
            (10, 100),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.45,
            (255, 255, 255),
            1,
            cv2.LINE_AA,
        )

        if reasons:
            cv2.putText(
                frame,
                "Signals: " + ", ".join(reasons[:2]),
                (10, 125),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.42,
                color,
                1,
                cv2.LINE_AA,
            )

        return frame, status, metrics

    @staticmethod
    def _draw_status(frame, message, color):
        cv2.rectangle(
            frame,
            (0, 0),
            (frame.shape[1], 45),
            (30, 30, 30),
            -1,
        )

        cv2.putText(
            frame,
            message,
            (10, 30),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.58,
            color,
            2,
            cv2.LINE_AA,
        )

    def close(self):
        self.pose.close()
        self.face_mesh.close()

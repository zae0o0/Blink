
"""Webcam capture utilities."""

import cv2

from app.config import CAMERA_INDEX, FRAME_WIDTH, FRAME_HEIGHT


class Camera:
    def __init__(self, camera_index=CAMERA_INDEX):
        self.camera_index = camera_index
        self.capture = None

    def start(self):
        """Open the webcam."""
        if self.capture is not None and self.capture.isOpened():
            return True

        self.capture = cv2.VideoCapture(self.camera_index)

        if not self.capture.isOpened():
            self.capture.release()
            self.capture = None
            return False

        self.capture.set(cv2.CAP_PROP_FRAME_WIDTH, FRAME_WIDTH)
        self.capture.set(cv2.CAP_PROP_FRAME_HEIGHT, FRAME_HEIGHT)

        return True

    def read(self):
        """Return (success, frame), or (False, None)."""
        if self.capture is None or not self.capture.isOpened():
            return False, None

        success, frame = self.capture.read()

        if not success:
            return False, None

        frame = cv2.flip(frame, 1)
        return True, frame

    def stop(self):
        """Release the webcam."""
        if self.capture is not None:
            self.capture.release()
            self.capture = None

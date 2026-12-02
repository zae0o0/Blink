
import cv2

from app.backend.camera import Camera
from app.backend.posture import PostureDetector


def main():
    camera = Camera()
    detector = PostureDetector()

    if not camera.start():
        print("Could not open webcam.")
        detector.close()
        return

    print("Posture test started.")
    print("Sit comfortably upright during calibration.")
    print("Press Q to exit.")

    try:
        while True:
            success, frame = camera.read()

            if not success:
                print("Could not read camera frame.")
                break

            frame, status, metrics = detector.process(frame)

            cv2.imshow("ErgoVision - Posture Test", frame)

            key = cv2.waitKey(1) & 0xFF

            if key == ord("q") or key == 27:
                break

    finally:
        camera.stop()
        detector.close()
        cv2.destroyAllWindows()


if __name__ == "__main__":
    main()

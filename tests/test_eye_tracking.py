
import cv2

from app.backend.camera import Camera
from app.backend.eye_tracking import EyeTracker


def main():
    camera = Camera()
    tracker = EyeTracker()
    window_name = "BioSentry - Eye Tracking"

    try:
        if not camera.start():
            print("Could not open webcam.")
            return

        print("BioSentry eye-tracking test started.")
        print("Press Q or ESC in the camera window to exit.")
        print("You can also press Ctrl+C in this terminal.")

        while True:
            success, frame = camera.read()

            if not success:
                print("Could not read camera frame.")
                break

            frame, status, metrics = tracker.process(frame)

            cv2.imshow(window_name, frame)

            # Process keyboard events from the OpenCV window.
            key = cv2.waitKey(10)
            if key != -1:
                key &= 0xFF

                if key in (ord("q"), ord("Q"), 27):
                    print("Exit key detected.")
                    break

            # Exit if the camera window was closed manually.
            try:
                if cv2.getWindowProperty(
                    window_name, cv2.WND_PROP_VISIBLE
                ) < 1:
                    break
            except cv2.error:
                break

    except KeyboardInterrupt:
        print("Interrupted from terminal.")

    finally:
        camera.stop()
        tracker.close()
        cv2.destroyAllWindows()
        print("BioSentry eye tracker stopped.")


if __name__ == "__main__":
    main()

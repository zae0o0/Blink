
"""Basic ErgoVision environment test."""

from app.backend.camera import Camera


def main():
    camera = Camera()

    if not camera.start():
        print("ERROR: Could not open webcam.")
        print("Check camera permissions and close other camera apps.")
        return

    print("Camera started! Press Q in the video window to quit.")

    import cv2

    try:
        while True:
            success, frame = camera.read()

            if not success:
                print("ERROR: Could not read camera frame.")
                break

            cv2.imshow("ErgoVision - Camera Test", frame)

            if cv2.waitKey(1) & 0xFF == ord("q"):
                break
    finally:
        camera.stop()
        cv2.destroyAllWindows()
        print("Camera released successfully.")


if __name__ == "__main__":
    main()

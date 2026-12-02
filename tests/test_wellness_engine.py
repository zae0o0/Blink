
import cv2

from app.backend.camera import Camera
from app.backend.wellness_engine import WellnessEngine


def main():
    camera = Camera()
    engine = None
    paused = False

    try:
        if not camera.start():
            print("Could not open webcam. Check camera permissions.")
            return

        engine = WellnessEngine(hydration_interval=30)

        print("\nBioSentry | Integrated Wellness Monitor")
        print("W: Log water intake")
        print("S: Snooze hydration reminder for 10 seconds")
        print("D: Dismiss hydration reminder")
        print("T: Report thirst")
        print("E: Report eye discomfort")
        print("C: Clear thirst and eye-discomfort reports")
        print("P: Pause/resume reminders")
        print("I: Show wellness suggestions in terminal")
        print("Q or Esc: Quit\n")

        while True:
            success, frame = camera.read()
            if not success:
                print("Could not read webcam frame.")
                break

            result = engine.process(frame)
            display = result["posture_frame"].copy()

            # Add eye-tracking status and metrics to the same camera window.
            eye_status = result["eye_status"]
            eye_metrics = result["eye_metrics"]
            hydration = result["hydration"]

            cv2.putText(
                display,
                f"Eyes: {eye_status}",
                (10, 115),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.55,
                (255, 255, 255),
                2,
                cv2.LINE_AA,
            )

            blink_rate = eye_metrics.get("blinks_per_minute", 0)
            blink_count = eye_metrics.get("blink_count", 0)
            cv2.putText(
                display,
                f"Blinks: {blink_count} | Last 60s: {blink_rate}",
                (10, 145),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.55,
                (255, 255, 255),
                2,
                cv2.LINE_AA,
            )

            if hydration["due"]:
                hydration_text = "Hydration check-in DUE"
                hydration_color = (0, 0, 255)
            elif not hydration["session_active"]:
                hydration_text = "Reminders PAUSED"
                hydration_color = (0, 165, 255)
            else:
                seconds = hydration["next_reminder_in_seconds"]
                hydration_text = (
                    f"Next hydration check: {seconds}s"
                    if seconds is not None
                    else "Hydration reminder inactive"
                )
                hydration_color = (0, 220, 0)

            cv2.putText(
                display,
                hydration_text,
                (10, 175),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.55,
                hydration_color,
                2,
                cv2.LINE_AA,
            )

            # Display the most relevant wellness suggestion.
            suggestions = result["suggestions"]
            if suggestions:
                message = suggestions[0]["message"]
                # Keep the text short enough to fit the camera window.
                if len(message) > 75:
                    message = message[:72] + "..."
                cv2.putText(
                    display,
                    message,
                    (10, display.shape[0] - 20),
                    cv2.FONT_HERSHEY_SIMPLEX,
                    0.45,
                    (0, 220, 255),
                    1,
                    cv2.LINE_AA,
                )

            cv2.imshow("BioSentry - Wellness Monitor", display)

            key = cv2.waitKey(1) & 0xFF

            if key in (ord("q"), 27):
                break
            elif key == ord("w"):
                engine.log_water()
                print("Water intake logged. Timer reset.")
            elif key == ord("s"):
                engine.snooze_hydration(seconds=10)
                print("Hydration reminder snoozed for 10 seconds.")
            elif key == ord("d"):
                engine.dismiss_hydration()
                print("Current hydration reminder dismissed.")
            elif key == ord("t"):
                engine.report_thirst(True)
                print("Thirst reported.")
            elif key == ord("e"):
                engine.report_eye_discomfort(True)
                print("Eye discomfort reported.")
            elif key == ord("c"):
                engine.report_thirst(False)
                engine.report_eye_discomfort(False)
                print("Thirst and eye-discomfort reports cleared.")
            elif key == ord("p"):
                paused = not paused
                engine.set_session_active(not paused)
                print("Reminders paused." if paused else "Reminders resumed.")
            elif key == ord("i"):
                print("\nWellness suggestions:")
                for item in result["suggestions"]:
                    print(f"- [{item['type']}] {item['message']}")
                if not result["suggestions"]:
                    print("- No suggestions right now.")

    except Exception as exc:
        print(f"Error: {type(exc).__name__}: {exc}")
        raise
    finally:
        camera.stop()
        if engine is not None:
            engine.close()
        cv2.destroyAllWindows()
        print("BioSentry stopped. Camera released.")


if __name__ == "__main__":
    main()

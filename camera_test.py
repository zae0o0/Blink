
import cv2

cap = cv2.VideoCapture(0)

if not cap.isOpened():
    print("Camera not available!")
    exit()

print("Camera working! Press q to quit.")

while True:
    ret, frame = cap.read()

    if not ret:
        print("Could not read frame.")
        break

    cv2.imshow("ErgoVision Camera Test", frame)

    if cv2.waitKey(1) & 0xFF == ord("q"):
        break

cap.release()
cv2.destroyAllWindows()

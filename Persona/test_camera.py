import cv2

cap = cv2.VideoCapture(0, cv2.CAP_DSHOW)

while True:
    ret, frame = cap.read()
    print("frame:", ret)

    if ret:
        cv2.imshow("test", frame)

    if cv2.waitKey(1) == 27:
        break
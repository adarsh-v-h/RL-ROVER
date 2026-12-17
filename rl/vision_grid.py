# Shared OpenCV preprocessor
import os
import cv2
import numpy as np

HOMOGRAPHY_FILE = os.path.join(os.path.dirname(__file__), "homography.npy")

def camera_3d_to_2d_grid(bgr_320x240: np.ndarray) -> np.ndarray:
    """Warps 320x240 angled ESP32-CAM frame into a 64x64 top-down obstacle grid [0.0, 1.0]."""
    if os.path.exists(HOMOGRAPHY_FILE):
        H = np.load(HOMOGRAPHY_FILE)
        warped = cv2.warpPerspective(bgr_320x240, H, (200, 200))
    else:
        # Fallback before calibration: bottom floor region
        warped = bgr_320x240[80:240, :]

    gray = cv2.cvtColor(warped, cv2.COLOR_BGR2GRAY)
    blurred = cv2.GaussianBlur(gray, (5, 5), 0)
    # Isolates obstacles (white=1.0) vs clear floor (black=0.0)
    mask = cv2.adaptiveThreshold(
        blurred, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, cv2.THRESH_BINARY_INV, 15, 5
    )
    grid_64 = cv2.resize(mask, (64, 64), interpolation=cv2.INTER_AREA)
    return (grid_64.flatten() / 255.0).astype(np.float32)

def calibrate_4_points(sample_img_path: str):
    """Click 4 floor corners (Top-Left, Top-Right, Bottom-Right, Bottom-Left) to save homography.npy."""
    img = cv2.imread(sample_img_path)
    img = cv2.resize(img, (320, 240))
    pts = []

    def click_event(event, x, y, flags, param):
        if event == cv2.EVENT_LBUTTONDOWN and len(pts) < 4:
            pts.append([x, y])
            cv2.circle(img, (x, y), 4, (0, 255, 0), -1)
            cv2.imshow("Click 4 Floor Corners (TL, TR, BR, BL)", img)

    cv2.imshow("Click 4 Floor Corners (TL, TR, BR, BL)", img)
    cv2.setMouseCallback("Click 4 Floor Corners (TL, TR, BR, BL)", click_event)
    while len(pts) < 4:
        cv2.waitKey(20)
    cv2.destroyAllWindows()

    src = np.array(pts, dtype=np.float32)
    dst = np.array([[0, 0], [200, 0], [200, 200], [0, 200]], dtype=np.float32)
    H = cv2.getPerspectiveTransform(src, dst)
    np.save(HOMOGRAPHY_FILE, H)
    print(f"Saved 3D->2D homography matrix to {HOMOGRAPHY_FILE}")

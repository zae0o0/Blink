
"""Central configuration for ErgoVision."""

# Camera
CAMERA_INDEX = 0
FRAME_WIDTH = 640
FRAME_HEIGHT = 480
PROCESS_EVERY_N_FRAMES = 2

# Posture detection
POSTURE_CALIBRATION_SECONDS = 5
POSTURE_ALERT_SECONDS = 4.0
POSTURE_DEVIATION_THRESHOLD = 0.12

# Eye tracking
BLINK_WINDOW_SECONDS = 60
EAR_CLOSED_THRESHOLD = 0.20
EAR_OPEN_THRESHOLD = 0.23

# Approximate reference rates are 15/min at rest and 5–7/min on screens.
# Below 6/min is only a comfort cue, never an individual medical threshold.
# Reference: https://aao.org/eye-health/tips-prevention/computer-usage
LOW_BLINK_THRESHOLD_PER_MINUTE = 6
BLINK_RATE_WINDOW_SECONDS = 60
LOW_BLINK_SUSTAINED_SECONDS = 20
PROLONGED_EYE_CLOSURE_SECONDS = 1.5

# Hardware backlight target while an eye-comfort dim signal is active.
SCREEN_DIM_BRIGHTNESS_PERCENT = 0

# Hydration reminder
HYDRATION_INTERVAL_SECONDS = 30 * 60

# Gemma through Ollama
GEMMA_MODEL = "gemma4:e2b"

# App
APP_NAME = "ErgoVision"

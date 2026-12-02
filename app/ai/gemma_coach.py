
"""Local Gemma-powered wellness coach for BioSentry.

Uses Ollama's local API. Webcam images are never sent to the LLM.
Only compact, structured wellness measurements are submitted.
"""

import json
import threading
import time

import requests
from app.config import GEMMA_MODEL


class GemmaCoach:
    API_URL = "http://localhost:11434/api/chat"
    MODEL_NAME = GEMMA_MODEL

    # Refresh quickly after new measurements and periodically even when a
    # session remains stable, so the coach does not go quiet after one reply.
    REQUEST_INTERVAL_SECONDS = 20
    UNCHANGED_CONTEXT_REFRESH_SECONDS = 75
    REQUEST_TIMEOUT_SECONDS = 90
    MAX_SUGGESTION_LENGTH = 500
    KEEP_ALIVE = "10m"

    SYSTEM_PROMPT = """
You are BioSentry, a thoughtful desktop wellness companion.

You receive structured measurements from a computer-vision application.
Provide concise, practical, non-judgmental advice for comfortable computer
use.

Rules:
- Use only the supplied measurements and user feedback.
- Never claim that webcam measurements prove a person has dry eyes,
  a medical condition, or a particular diagnosis.
- A low blink rate is not proof that someone is tired or has dry eyes.
- Describe a low blink warning as a screen-comfort cue; only say the user
  feels discomfort when they explicitly report it.
- Do not recommend drinking excessive amounts of water.
- Do not invent measurements, events, or user preferences.
- Do not repeat every metric back to the user.
- Focus on the most relevant current signal and connect the advice to it.
- Treat the measurements as limited wellness signals, not diagnoses.
- When posture, eye comfort, and hydration are all normal, vary the
  preventive suggestion instead of repeating generic encouragement.
- Give one or two short sentences, ideally under 50 words.
- Prefer a concrete, relevant action over generic motivational language.
- If no concern is apparent, offer one brief preventive suggestion.
- Do not mention that you are an AI or explain your internal process.
- Do not use markdown headings or bullet lists in the response.
"""

    def __init__(self):
        self._lock = threading.Lock()
        self._worker_running = False
        self._last_request_time = 0.0
        self._latest_suggestion = None
        self._last_error = None
        self._last_context_key = None
        self._latest_sources = []
        self._closed = False

    def request_suggestion(self, context):
        """Queue a non-blocking request when the rate limit allows it."""
        if self._closed:
            return

        safe_context = self._sanitize_context(context)
        context_key = tuple(sorted(safe_context.items()))
        now = time.monotonic()

        with self._lock:
            if self._worker_running:
                return

            since_last_request = now - self._last_request_time
            if since_last_request < self.REQUEST_INTERVAL_SECONDS:
                return

            # Refresh when measurements change, and occasionally refresh a
            # stable session so the coach remains an active feature.
            if (
                context_key == self._last_context_key
                and self._latest_suggestion
                and since_last_request < self.UNCHANGED_CONTEXT_REFRESH_SECONDS
            ):
                return

            self._worker_running = True
            self._last_request_time = now
            self._last_context_key = context_key

        worker = threading.Thread(
            target=self._generate,
            args=(safe_context,),
            daemon=True,
            name="BioSentry-GemmaCoach",
        )
        worker.start()

    @staticmethod
    def _sanitize_context(context):
        """Allow only known, compact measurement fields into the prompt."""
        allowed_fields = (
            "session_minutes",
            "signals",
            "posture_status",
            "posture_reasons",
            "face_detected",
            "eyes_calibrated",
            "blink_rate_per_minute",
            "blink_tracking_seconds",
            "low_blink_threshold_per_minute",
            "eye_closed",
            "low_blink_warning",
            "prolonged_eye_closure",
            "user_reported_eye_discomfort",
            "user_reported_thirst",
            "water_log_count",
            "hydration_status",
        )

        safe = {}
        for field in allowed_fields:
            if field in context:
                value = context[field]

                if isinstance(value, (str, int, float, bool)):
                    safe[field] = value
                elif (
                    isinstance(value, (list, tuple))
                    and all(isinstance(item, str) for item in value[:5])
                ):
                    safe[field] = list(value[:5])

        return safe

    def _generate(self, context):
        try:
            prompt_data = {"current_session_measurements": context}
            response = requests.post(
                self.API_URL,
                json={
                    "model": self.MODEL_NAME,
                    "stream": False,
                    # Gemma 4 otherwise spends a small output budget on
                    # reasoning and can return an empty message.content.
                    "think": False,
                    "keep_alive": self.KEEP_ALIVE,
                    "messages": [
                        {
                            "role": "system",
                            "content": self.SYSTEM_PROMPT,
                        },
                        {
                            "role": "user",
                            "content": (
                                "Create a brief wellness suggestion using "
                                "the current measurements below. Return only the user-facing "
                                "suggestion:\n"
                                f"{json.dumps(prompt_data, ensure_ascii=False)}"
                            ),
                        },
                    ],
                    "options": {
                        "temperature": 0.4,
                        "num_predict": 180,
                    },
                },
                timeout=(
                    3,
                    self.REQUEST_TIMEOUT_SECONDS,
                ),
            )
            response.raise_for_status()

            data = response.json()
            suggestion = (
                data.get("message", {}).get("content", "").strip()
            )

            if not suggestion:
                raise ValueError("Gemma returned an empty response.")

            suggestion = suggestion[:self.MAX_SUGGESTION_LENGTH]

            with self._lock:
                if not self._closed:
                    self._latest_suggestion = suggestion
                    self._latest_sources = []
                    self._last_error = None

        except requests.RequestException as exc:
            with self._lock:
                self._last_error = (
                    "Gemma is unavailable. Check that Ollama is running "
                    f"and the model '{self.MODEL_NAME}' is installed. "
                    f"Details: {exc}"
                )

        except (ValueError, KeyError, TypeError) as exc:
            with self._lock:
                self._last_error = f"Could not read Gemma's response: {exc}"

        finally:
            with self._lock:
                self._worker_running = False

    def get_latest_suggestion(self):
        """Return the latest generated advice without waiting for inference."""
        with self._lock:
            return self._latest_suggestion

    def get_latest_sources(self):
        with self._lock:
            return list(self._latest_sources)

    def get_status(self):
        """Return a simple status for debugging or the dashboard."""
        with self._lock:
            if self._closed:
                return "stopped"
            if self._worker_running:
                return "generating"
            if self._latest_suggestion:
                return "ready"
            if self._last_error:
                return "unavailable"
            return "waiting"

    def get_last_error(self):
        with self._lock:
            return self._last_error

    def close(self):
        """Prevent new requests; an active local request may finish."""
        with self._lock:
            self._closed = True

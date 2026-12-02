# Blink

Blink is a Windows desktop wellness companion for people who spend long
periods at a computer. It monitors webcam-based posture and blink cues, offers
break and hydration reminders, and can dim the display when a sustained low
blink rate suggests that an eye break may help.

Blink is a comfort aid, not a medical device. Webcam signals cannot diagnose
dry eyes, fatigue, or a posture-related condition.

## Features

- Live webcam preview and posture-change monitoring, calibrated to your
  starting position.
- Blink-rate tracking after a full, uninterrupted 60-second tracking window.
  Automatic dimming requires a measured rate below 6 blinks per minute for a
  further sustained period. Brightness returns when the rate rises above 6.
- Display brightness control with a window-dimming fallback when hardware
  brightness cannot be controlled. Dimming can be switched off in the app.
- Hydration check-ins, water logging, and a 10-minute snooze.
- Windows notifications for posture and hydration reminders.
- Global keyboard shortcuts (when Windows allows them):

  | Shortcut | Action |
  | --- | --- |
  | `Ctrl+Alt+W` | Log water |
  | `Ctrl+Alt+S` | Snooze hydration for 10 minutes |
  | `Ctrl+Alt+E` | Report eye discomfort / feeling better |
  | `Ctrl+Alt+F11` | Restore brightness |

## Requirements

- Windows 10 or 11
- Python and a working webcam
- Ollama for the local AI coach (optional; the monitoring features can run
  without the model)
- A display that supports software brightness control for hardware dimming;
  otherwise Blink uses an app-window dimming fallback

## Install and run

Open PowerShell in the project directory and create a virtual environment:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
```

Install [Ollama](https://ollama.com/download), then download the configured
Gemma model and start Ollama:

```powershell
ollama pull gemma4:e2b
ollama serve
```

In another PowerShell window, with the virtual environment activated, launch
Blink:

```powershell
python -m app.main
```

Press **Start** in the dashboard and allow camera access. The first moments
are used to calibrate posture and eye tracking; keep your face visible and
look toward the camera during eye calibration. Use **Pause** or **Stop** to
end camera processing.

## AI coach and training data

The coach calls the local Ollama API and uses `gemma4:e2b`. Blink sends the
coach structured measurements and user feedback (such as posture status,
blink rate, and water logs); webcam images are not sent to Gemma. If Ollama or
the model is unavailable, the app continues to provide its built-in guidance.

The optional fine-tuning workflow uses the public
[Anthropometry and Ergonomics dataset](https://huggingface.co/datasets/JatinkInnovision/Anthropometry_Ergonomics).
The source JSONL is in `data/raw/anthropomatery_ver1.jsonl`. Prepare filtered
train and validation files with:

```powershell
python training/prepare_dataset.py
```

Fine-tuning is a separate, optional workflow and is not required to run Blink.
The provided QLoRA script targets `google/gemma-4-E2B-it` and expects a Linux
CUDA environment, training dependencies, and a Hugging Face token configured
as `HF_TOKEN`:

```bash
pip install -r requirements-training.txt
python training/train_gemma.py
```

The resulting adapter is not automatically installed into Ollama. It must be
converted or merged into a format supported by your local Ollama setup before
the app can use it. Until then, Blink uses the configured base model.

## Privacy

Camera frames are processed locally for posture and eye tracking and are not
sent to the AI model. The Gemma coach runs through Ollama on the same computer;
only structured wellness signals are sent to its local API. Review Ollama's
configuration before exposing its API beyond your computer.

## Licensing

Blink's original project code and documentation are licensed under the MIT
License; see [LICENSE](LICENSE). Third-party components retain their own
licenses. Gemma 4 and the training dataset are Apache-2.0; see
[THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md) for details.

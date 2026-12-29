# KG — Python Real-Time DSP & Multitrack Audio Workstation

A cross-platform (Windows & macOS) Python multitrack audio recording, playback, and real-time DSP application featuring live vocal recording, punch-in overdubbing, EQ, mixer controls, and spectrum visualization.

---

## Project Structure

* `dsp_kg91.py` — Main KG9 multitrack recording & playback GUI application
* `airplay_deck5.py` — Live audio capture & AirPlay / virtual cable deck
* `dsp_engine.py` — Core real-time DSP audio processing engine
* `dsp_multitrack.py` — Lock-free multitrack buffer management & vocal alignment
* `dsp_mixer.py` — Multi-channel audio mixing & gain staging
* `dsp_eq.py` — Equalizer and vocal effect presets
* `dsp_recorder.py` — Audio input recording and silence detection
* `dsp_playlist.py` — Backing track queue and playback management
* `dsp_spectrum.py` — Real-time frequency spectrum and waveform telemetry

---

## Prerequisites

### 1. Python & Packages
Requires **Python 3.10+**. Install the required Python libraries:

```bash
pip install numpy scipy sounddevice librosa soundfile
```
*(Note: `tkinter` is included with standard Python on Windows. On macOS, if using Homebrew Python, install it via `brew install python-tk`.)*

### 2. Virtual Audio Routing (For Loopback / System Audio Capture)
* **Windows:** Install [VB-Cable](https://vb-audio.com) (set `CABLE Input` / `CABLE Output` to 2-channel, 44.1 kHz or 48 kHz).
* **macOS:** Install [BlackHole 2ch](https://existential.audio) and grant **Microphone permission** to Terminal / VS Code in *System Settings → Privacy & Security → Microphone*.

---

## Quick Start

1. **Clone the repository:**
   ```bash
   git clone git@github.com:haoconglu-max/KG.git
   cd KG
   ```

2. **Launch the main workstation:**
   ```bash
   python dsp_kg91.py
   ```
   *(Or run `python airplay_deck5.py` for the live capture deck.)*

---

## Collaboration Workflow

Before making edits, always pull the latest changes:
```bash
git pull
```

After editing files, commit and push your updates:
```bash
git add .
git commit -m "Short description of changes"
git push
```

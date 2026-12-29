# --- Add-On Recorder Module (dsp_recorder.py) --- #

from tkinter import filedialog
import numpy as np
import soundfile as sf

is_recording = False
chunks = []


def feed(stereo_block):
    if is_recording:
        chunks.append(stereo_block.copy())


def toggle_save(sample_rate=48000):
    global is_recording, chunks
    if not is_recording:
        chunks = []
        is_recording = True
        return True
    is_recording = False
    if chunks:
        audio = np.vstack(chunks)
        path = filedialog.asksaveasfilename(
            defaultextension=".wav",
            filetypes=[("WAV Stereo", "*.wav"), ("MP3 Stereo", "*.mp3")]
        )
        if path:
            sf.write(path, audio, sample_rate)
    chunks = []
    return False

import tkinter as tk
from tkinter import filedialog, messagebox
import numpy as np
import sounddevice as sd
import soundfile as sf
import dsp_engine as eng
import dsp_recorder as rec

# Mixer & Deck State
music_data = np.zeros((0, 2), dtype=np.float32)
play_idx = 0
is_playing = False
mic_gain = 1.0
music_gain = 0.75

mute_mic = False         # new
mute_music = False     # new

stream = None
use_blackhole = False


def load_track():
    global music_data, play_idx, is_playing
    path = filedialog.askopenfilename(filetypes=[("Audio Files", "*.wav *.mp3 *.flac *.ogg")])
    if not path:
        return
    data, fs = sf.read(path, dtype="float32", always_2d=True)
    if data.shape[1] == 1:
        data = np.column_stack((data, data))
    if fs != eng.SAMPLE_RATE:
        new_len = int(len(data) * eng.SAMPLE_RATE / fs)
        x_old = np.linspace(0, 1, len(data))
        x_new = np.linspace(0, 1, new_len)
        data = np.column_stack([np.interp(x_new, x_old, data[:, ch]) for ch in range(2)]).astype(np.float32)
    music_data = data
    play_idx = 0
    is_playing = True
    track_lbl.config(text=f"🎵 TRACK: {path.split('/')[-1]}")


def mixer_callback(indata, outdata, frames, time, status):
    global play_idx, is_playing
    # 1. Process Live Mic / Input through Vocal DSP Rack
    # mic_in = indata.copy() * mic_gain
    # vocal_wet = eng.process_block(mic_in)
    mic_in = indata.copy() * (0.0 if mute_mic else mic_gain)
    vocal_wet = eng.process_block(mic_in)


    # 2. Read Backing Music Chunk
    music_chunk = np.zeros((frames, 2), dtype=np.float32)
    if is_playing and len(music_data) > 0:
        end = play_idx + frames
        if end <= len(music_data):
            music_chunk[:] = music_data[play_idx:end]
            play_idx = end
        else:
            rem = len(music_data) - play_idx
            music_chunk[:rem] = music_data[play_idx:]
            play_idx = 0
            is_playing = False

    # 3. Sum Master Stereo Bus with soft-clip protection
    # master = np.tanh(vocal_wet + music_chunk * music_gain)

    master = np.tanh(vocal_wet + music_chunk * (0.0 if mute_music else music_gain))

    eng.scope_out = master
    rec.feed(master)
    outdata[:] = master


# --- Dark-Mode Mixer UI ---
root = tk.Tk()
root.title("GEM DSP // 2-Ch Stereo Vocal & Music Mixer")
root.geometry("860x620")
root.configure(bg="#12141a")

tk.Label(root, text="🎛️ GEM STEREO VOCAL & MUSIC MIXER", font=("Consolas", 15, "bold"), fg="#00f5d4", bg="#12141a").pack(pady=(10, 2))
track_lbl = tk.Label(root, text="NO BACKING TRACK LOADED — CLICK 'OPEN TRACK'", font=("Consolas", 9, "bold"), fg="#a0aab8", bg="#12141a")
track_lbl.pack(pady=(0, 6))

scope = tk.Canvas(root, width=800, height=160, bg="#0b0d12", highlightthickness=1, highlightbackground="#2b3040")
scope.pack(pady=4)


def add_slider(label, frm, to, res, init_val, cb):
    row = tk.Frame(root, bg="#12141a")
    row.pack(fill="x", padx=25, pady=2)
    tk.Label(row, text=label, width=16, anchor="w", font=("Consolas", 10, "bold"), fg="#e0e6ed", bg="#12141a").pack(side="left")
    s = tk.Scale(
        row, from_=frm, to=to, resolution=res, orient="horizontal", length=590,
        bg="#12141a", fg="#00f5d4", troughcolor="#0b0d12", highlightthickness=0, command=cb
    )
    s.set(init_val)
    s.pack(side="right")
    return s


def set_mic(v):
    global mic_gain
    mic_gain = float(v)


def set_music(v):
    global music_gain
    music_gain = float(v)


s_mic = add_slider("MIC / IN GAIN", 0.00, 2.60, 0.02, mic_gain, set_mic)          # --- mic gain 2.00 --> 2.60
s_mus = add_slider("MUSIC GAIN", 0.00, 1.50, 0.02, music_gain, set_music)
s_del = add_slider("VOCAL DELAY (s)", 0.03, 1.40, 0.01, eng.params["delay_sec"], lambda v: eng.params.update({"delay_sec": float(v)}))
s_fb = add_slider("ECHO FEEDBACK", 0.00, 0.90, 0.01, eng.params["feedback"], lambda v: eng.params.update({"feedback": float(v)}))
s_mix = add_slider("VOCAL WET/DRY", 0.00, 1.00, 0.01, eng.params["mix"], lambda v: eng.params.update({"mix": float(v)}))
s_bit = add_slider("VOCAL BIT DEPTH", 4, 16, 1, eng.params["bit_depth"], lambda v: eng.params.update({"bit_depth": int(float(v))}))

bar = tk.Frame(root, bg="#12141a")
bar.pack(pady=12)


def start_stream(in_dev=None):
    global stream
    if stream is not None:
        stream.stop(); stream.close()
    info = sd.query_devices(in_dev, kind="input")
    in_ch = min(2, info["max_input_channels"])
    stream = sd.Stream(samplerate=eng.SAMPLE_RATE, blocksize=eng.BLOCK_SIZE, device=(in_dev, None), channels=(in_ch, 2), dtype="float32", callback=mixer_callback)
    stream.start()
    in_btn.config(text=f"IN: {info['name'][:12].upper()}")


def toggle_bh():
    global use_blackhole
    if not use_blackhole:
        idx = next((i for i, d in enumerate(sd.query_devices()) if "blackhole" in d["name"].lower() and d["max_input_channels"] > 0), None)
        if idx is None:
            messagebox.showinfo("BlackHole Not Found", "BlackHole 2ch driver not detected on this machine.")
            return
        use_blackhole = True; start_stream(idx); in_btn.config(bg="#00f5d4", fg="#0b0d12")
    else:
        use_blackhole = False; start_stream(None); in_btn.config(bg="#252a37", fg="#00f5d4")


def toggle_play():
    global is_playing
    if len(music_data) > 0:
        is_playing = not is_playing


def toggle_pp():
    eng.params["ping_pong"] = not eng.params["ping_pong"]
    pp_btn.config(text=f"PING-PONG: {'ON' if eng.params['ping_pong'] else 'OFF'}", bg="#00bbf9" if eng.params["ping_pong"] else "#252a37", fg="#0b0d12" if eng.params["ping_pong"] else "#ffffff")

def toggle_byp():
    eng.params["bypass"] = not eng.params["bypass"]
    b_btn.config(text=f"DSP BYPASS: {'ON' if eng.params['bypass'] else 'OFF'}", bg="#ff4d6d" if eng.params['bypass'] else "#252a37")


# ----- newly added
def toggle_mute_mic():
    global mute_mic
    mute_mic = not mute_mic
    mm_btn.config(text=f"MIC: {'MUTED' if mute_mic else 'ON'}", bg="#ff4d6d" if mute_mic else "#252a37")

def toggle_mute_mus():
    global mute_music
    mute_music = not mute_music
    mu_btn.config(text=f"MUSIC: {'MUTED' if mute_music else 'ON'}", bg="#ff4d6d" if mute_music else "#252a37")
#-------------


def toggle_rec():
    active = rec.toggle_save(eng.SAMPLE_RATE)
    rec_btn.config(text="⏹ SAVE MIX" if active else "● REC MIX", bg="#ff0055" if active else "#252a37", fg="#ffffff" if active else "#ff4d6d")


tk.Button(bar, text="📂 OPEN TRACK", bg="#00f5d4", fg="#0b0d12", font=("Consolas", 9, "bold"), command=load_track).pack(side="left", padx=4)
tk.Button(bar, text="⏯ PLAY/PAUSE", bg="#252a37", fg="#ffffff", font=("Consolas", 9, "bold"), command=toggle_play).pack(side="left", padx=4)
in_btn = tk.Button(bar, text="IN: DEFAULT", bg="#252a37", fg="#00f5d4", font=("Consolas", 9, "bold"), command=toggle_bh)
in_btn.pack(side="left", padx=4)
pp_btn = tk.Button(bar, text="PING-PONG: ON", bg="#00bbf9", fg="#0b0d12", font=("Consolas", 9, "bold"), command=toggle_pp)
pp_btn.pack(side="left", padx=4)
b_btn = tk.Button(bar, text="DSP BYPASS: OFF", bg="#252a37", fg="#ffffff", font=("Consolas", 9, "bold"), command=toggle_byp)
b_btn.pack(side="left", padx=4)


mm_btn = tk.Button(bar, text="MIC: ON", bg="#252a37", fg="#ffffff", font=("Consolas", 9, "bold"), command=toggle_mute_mic)
mm_btn.pack(side="left", padx=4)
mu_btn = tk.Button(bar, text="MUSIC: ON", bg="#252a37", fg="#ffffff", font=("Consolas", 9, "bold"), command=toggle_mute_mus)
mu_btn.pack(side="left", padx=4)


rec_btn = tk.Button(bar, text="● REC MIX", bg="#252a37", fg="#ff4d6d", font=("Consolas", 9, "bold"), command=toggle_rec)
rec_btn.pack(side="left", padx=5)


def draw():
    scope.delete("all")
    scope.create_line(0, 80, 800, 80, fill="#1f2430")
    step = max(1, len(eng.scope_out) // 195)
    c_l, c_r = [], []
    for i, (l_val, r_val) in enumerate(eng.scope_out[::step]):
        x = i * 4.1
        c_l.extend([x, 80 - l_val * 70])
        c_r.extend([x, 80 - r_val * 70])
    if len(c_l) >= 4:
        scope.create_line(c_l, fill="#00f5d4", width=1.8)
        scope.create_line(c_r, fill="#f15bb5", width=1.8)
    root.after(33, draw)


start_stream(None)
draw()
root.mainloop()
if stream:
    stream.stop(); stream.close()

# --- dsp_player5.py (Stereo Media Deck + Live Input/BlackHole Capture + REC) --- #

import os

import sys

if sys.platform == "win32":
    try:
        import ctypes
        ctypes.windll.kernel32.SetPriorityClass(ctypes.windll.kernel32.GetCurrentProcess(), 0x00000080)
    except Exception:
        pass


import tkinter as tk

from tkinter import filedialog

import numpy as np

import sounddevice as sd

import soundfile as sf

import dsp_engine as eng

import dsp_recorder as rec

import dsp_eq as eq

import dsp_playlist as pl

import time

from dsp_spectrum import SpectrumAnalyzer




audio_data = np.zeros((0, 2), dtype=np.float32)

play_idx = 0

is_playing = False

is_seeking = False

capture_input = False
is_blackhole_src = False   ### ---

in_gain = 1.0


vocal_data = np.zeros((0, 2), dtype=np.float32)
# sync_ms = -80
sync_ms = -100 if sys.platform == "darwin" else -300
vocal_gain = 2.50
music_gain = 0.85

eng.params["dither_on"] = False
eng.params["bit_depth"] = 24 




def fmt_time(samples):

    sec = max(0, int(samples / eng.SAMPLE_RATE))

    return f"{sec // 60:02d}:{sec % 60:02d}"







def get_input_devices():

    hostapis = sd.query_hostapis()

    devs = []

    for idx, d in enumerate(sd.query_devices()):

        if d["max_input_channels"] > 0:

            api_name = hostapis[d["hostapi"]]["name"]

            if api_name in ("Core Audio", "Windows DirectSound", "Windows WASAPI"):

                devs.append((idx, f"{idx}: {d['name']} ({api_name})"))

    return devs







def play_path(path):

    global clip_until
    clip_until = 0.0

    global audio_data, vocal_data, play_idx, is_playing
    vocal_data = np.zeros((0, 2), dtype=np.float32)


    if not path:

        return

    data, fs = sf.read(path, dtype="float32", always_2d=True)






    if data.shape[-1] == 1:

        data = np.column_stack([data[:, 0], data[:, 0]])


    """
    if fs != eng.SAMPLE_RATE:

        x_old = np.linspace(0, 1, len(data))

        x_new = np.linspace(0, 1, int(len(data) * eng.SAMPLE_RATE / fs))

        data = np.column_stack([np.interp(x_new, x_old, data[:, ch]) for ch in range(2)]).astype(np.float32)
    """

    if fs != eng.SAMPLE_RATE:
        from math import gcd
        from scipy.signal import resample_poly
        g = gcd(int(eng.SAMPLE_RATE), int(fs))
        data = resample_poly(data, int(eng.SAMPLE_RATE) // g, int(fs) // g, axis=0).astype(np.float32)



    audio_data = data

    play_idx = 0

    eng.reset_buffers()

    rta.ring.fill(0)

    is_playing = True

    seek_bar.config(to=max(1, len(audio_data)))

    seek_bar.set(0)

    time_lbl.config(text=f"00:00 / {fmt_time(len(audio_data))}")

    track_lbl.config(text=pl.status_text())




def load_file():
    paths = filedialog.askopenfilenames(
        filetypes=[("Audio & GEM Projects", "*.wav *.mp3 *.flac *.ogg *.aiff *.aif *.kg")]
    )
    if not paths:
        return
    if len(paths) == 1 and paths[0].lower().endswith(".kg"):
        load_kg_project(paths[0])
    else:
        play_path(pl.set_files(paths))




def player_callback(indata, outdata, frames, time, status):
    global play_idx, is_playing
    total_len = max(len(audio_data), len(vocal_data))
    m_blk = np.zeros((frames, 2), dtype=np.float32)
    v_blk = np.zeros((frames, 2), dtype=np.float32)

    if is_playing and total_len > 0:
        if play_idx < len(audio_data):
            sl = audio_data[play_idx : play_idx + frames]
            m_blk[:len(sl)] = sl * (music_gain if len(vocal_data) > 0 or rec.is_recording else 1.0)
        if len(vocal_data) > 0:
            shift = int((sync_ms / 1000.0) * eng.SAMPLE_RATE)
            v_start = play_idx - shift
            for i in range(frames):
                idx = v_start + i
                if 0 <= idx < len(vocal_data):
                    v_blk[i] = vocal_data[idx] * vocal_gain
        play_idx += frames
        if play_idx >= total_len:
            play_idx = 0
            is_playing = False
            eng.reset_buffers()
            nxt = pl.next_track()
            if nxt:
                root.after(10, lambda p=nxt: play_path(p))

    if capture_input and indata is not None and indata.size > 0:
        mono = indata.flatten()
        live_in = np.column_stack((mono, mono)) if (indata.ndim == 1 or indata.shape[1] == 1) else indata[:, :2]
        if rec.is_recording and not is_blackhole_src:
            rec.feed(live_in * in_gain)  # Capture dry mic take cleanly!
        else:
            v_blk = v_blk + (live_in * in_gain * vocal_gain)

    wet_vocal = eng.process_block(v_blk)
    #mixed = np.tanh(wet_vocal + m_blk)
    mixed = np.tanh(wet_vocal) + m_blk   # keeps the warm tanh protection on vocals while leaving your backing music 100% clean and dynamic


    processed = eq.process_eq(mixed)
    if rec.is_recording and capture_input and not is_blackhole_src and indata is not None and indata.size > 0:
        mono = indata.flatten()
        eng.scope_out = np.column_stack((mono, mono)) * in_gain
    else:
        eng.scope_out = processed
    rta.push_audio(eng.scope_out)
    outdata[:] = processed





root = tk.Tk()

root.title("GEM DSP // Stereo WAV & MP3 Deck")

root.geometry("1100x860")

root.configure(bg="#12141a")





def make_btn(parent, text, bg, fg, cmd, padx=8, pady=4):

    lbl = tk.Label(

        parent, text=text, bg=bg, fg=fg,

        font=("Consolas", 9, "bold"), padx=padx, pady=pady,

        relief="raised", bd=1, cursor="hand2"

    )

    lbl.bind("<Button-1>", lambda e: cmd())

    return lbl


tk.Label(root, text="🎧 GEM STEREO PLAYER 24-Bit / 48KHz", font=("Consolas", 14, "bold"), fg="#00f5d4", bg="#12141a").pack(pady=(10, 2))

track_lbl = tk.Label(root, text="NO TRACK LOADED — CLICK 'OPEN WAV/MP3' OR ENABLE LIVE INPUT", font=("Consolas", 9, "bold"), fg="#a0aab8", bg="#12141a")

track_lbl.pack(pady=(0, 6))



scope = tk.Canvas(root, width=1050, height=120, bg="#0b0d12", highlightthickness=1, highlightbackground="#2b3040")
scope.pack(pady=(4, 1))
rta = SpectrumAnalyzer(scope, width=1050, height=120)



clip_until = 0.0
meter_cv = tk.Canvas(root, width=1050, height=32, bg="#0b0d12", highlightthickness=1, highlightbackground="#2b3040", cursor="hand2")
meter_cv.bind("<Button-1>", lambda e: globals().update(clip_until=0.0))
meter_cv.pack(pady=(1, 4))




# --- Interactive Progress Seek Bar + Timer ---

prog_row = tk.Frame(root, bg="#12141a")

prog_row.pack(fill="x", padx=25, pady=(2, 6))





def on_seek_rel(e):

    global play_idx, is_seeking

    play_idx = int(seek_bar.get())

    eng.reset_buffers()

    is_seeking = False





seek_bar = tk.Scale(

    prog_row, from_=0, to=100, orient="horizontal", length=910, showvalue=False,

    bg="#12141a", troughcolor="#0b0d12", activebackground="#00f5d4", highlightthickness=0

)

seek_bar.bind("<ButtonPress-1>", lambda e: globals().update(is_seeking=True))

seek_bar.bind("<ButtonRelease-1>", on_seek_rel)

seek_bar.pack(side="left")



time_lbl = tk.Label(prog_row, text="00:00 / 00:00", font=("Consolas", 10, "bold"), fg="#00f5d4", bg="#12141a")

time_lbl.pack(side="right")





def add_slider(label, frm, to, res, key, is_int=False):

    row = tk.Frame(root, bg="#12141a")

    row.pack(fill="x", padx=25, pady=3)

    tk.Label(row, text=label, width=15, anchor="w", font=("Consolas", 10, "bold"), fg="#e0e6ed", bg="#12141a").pack(side="left")

    s = tk.Scale(

        row, from_=frm, to=to, resolution=res, orient="horizontal", length=860,

        bg="#12141a", fg="#00f5d4", troughcolor="#0b0d12", highlightthickness=0,

        command=lambda v: eng.params.update({key: int(float(v)) if is_int else float(v)})

    )

    s.set(eng.params[key])

    s.pack(side="right")

    return s





s_del = add_slider("DELAY (sec)", 0.03, 1.40, 0.01, "delay_sec")

s_fb = add_slider("FEEDBACK", 0.00, 0.90, 0.01, "feedback")

s_mix = add_slider("WET / DRY", 0.00, 1.00, 0.01, "mix")

# s_bit = add_slider("BIT DEPTH", 4, 16, 1, "bit_depth", True)


add_slider_fn = lambda lbl, frm, to, res, val, cb, col="#00f5d4": (
    lambda r: (
        r.pack(fill="x", padx=25, pady=2),
        tk.Label(r, text=lbl, width=15, anchor="w", font=("Consolas", 10, "bold"), fg=col, bg="#12141a").pack(side="left"),
        (lambda s: (s.set(val), s.pack(side="right"), s)[-1])(
            tk.Scale(r, from_=frm, to=to, resolution=res, orient="horizontal", length=860, bg="#12141a", fg=col, troughcolor="#0b0d12", highlightthickness=0, command=cb)
        )
    )[-1]
)(tk.Frame(root, bg="#12141a"))

s_sync = add_slider_fn("VOCAL SYNC (ms)", -1000, 1000, 5, sync_ms, lambda v: globals().update(sync_ms=int(float(v))), "#f15bb5")
s_vgain = add_slider_fn("VOICE GAIN", 0.00, 5.00, 0.02, vocal_gain, lambda v: globals().update(vocal_gain=float(v)))
s_mgain = add_slider_fn("MUSIC GAIN", 0.00, 1.50, 0.02, music_gain, lambda v: globals().update(music_gain=float(v)))





# --- Highlighted Master Pre-Amp Volume Bar ---

vol_row = tk.Frame(root, bg="#1a1d26", pady=6)

vol_row.pack(fill="x", padx=25, pady=(6, 4))



tk.Label(

    vol_row, text="🔊 MASTER VOL", width=15, anchor="w",

    font=("Consolas", 11, "bold"), fg="#ffd166", bg="#1a1d26"

).pack(side="left", padx=(8, 0))



s_vol = tk.Scale(

    vol_row, from_=0.00, to=2.00, resolution=0.01, orient="horizontal",

    length=845, width=26, sliderlength=38,

    bg="#1a1d26", fg="#ffd166", troughcolor="#0b0d12",

    activebackground="#ff9f1c", highlightthickness=0,

    command=lambda v: setattr(eq, "master_vol", float(v))

)

s_vol.set(eq.master_vol)

s_vol.pack(side="right", padx=(0, 8))



# --- 5-Band Speaker & Amp Graphic EQ ---

eq_frame = tk.Frame(root, bg="#1a1d26", pady=6)

eq_frame.pack(fill="x", padx=25, pady=(6, 4))



tk.Label(eq_frame, text="SPEAKER EQ\n(±12 dB)", font=("Consolas", 9, "bold"), fg="#00bbf9", bg="#1a1d26", width=12).pack(side="left", padx=8)



eq_sliders = []

for idx, freq in enumerate(eq.BANDS):

    col = tk.Frame(eq_frame, bg="#1a1d26")

    col.pack(side="left", expand=True)

    lbl = f"{freq}Hz" if freq < 1000 else f"{freq/1000:.1f}k"

    s = tk.Scale(

        col, from_=12.0, to=-12.0, resolution=0.5, orient="vertical", length=95,

        bg="#1a1d26", fg="#00f5d4", troughcolor="#0b0d12", highlightthickness=0,

        command=lambda v, i=idx: eq.update_band(i, v, eng.SAMPLE_RATE)

    )

    s.set(0.0)

    s.pack()

    tk.Label(col, text=lbl, font=("Consolas", 8, "bold"), fg="#a0aab8", bg="#1a1d26").pack()

    eq_sliders.append(s)





def reset_eq_ui():

    eq.reset_flat()

    for s in eq_sliders:

        s.set(0.0)





flat_btn = make_btn(eq_frame, "FLAT\nRESET", "#252a37", "#00f5d4", reset_eq_ui, padx=8, pady=8)

flat_btn.pack(side="right", padx=10)





# --- Live Input / BlackHole / Mic Selector Row ---

in_row = tk.Frame(root, bg="#1a1d26", pady=5)

in_row.pack(fill="x", padx=25, pady=(4, 2))



tk.Label(in_row, text="🎙️ INPUT SOURCE:", font=("Consolas", 9, "bold"), fg="#00f5d4", bg="#1a1d26").pack(side="left", padx=(8, 4))



input_devs = get_input_devices()

dev_names = [label for _, label in input_devs] if input_devs else ["No Input Device"]

selected_dev_var = tk.StringVar(value=dev_names[0])



dev_menu = tk.OptionMenu(in_row, selected_dev_var, *dev_names, command=lambda _: restart_stream())

dev_menu.config(bg="#252a37", fg="#ffffff", font=("Consolas", 8, "bold"), highlightthickness=0, bd=0, width=42)

dev_menu["menu"].config(bg="#252a37", fg="#ffffff", font=("Consolas", 8))

dev_menu.pack(side="left", padx=4)





def toggle_capture():

    global capture_input

    capture_input = not capture_input

    cap_btn.config(
        text=f"LIVE IN: {'ON' if capture_input else 'OFF'}",

        bg="#00f5d4" if capture_input else "#252a37",

        fg="#0b0d12" if capture_input else "#ffffff"
    )

    restart_stream()




cap_btn = make_btn(in_row, "LIVE IN: OFF", "#252a37", "#ffffff", toggle_capture)

cap_btn.pack(side="right", padx=8)







# --- Transport & FX Button Bar ---

bar = tk.Frame(root, bg="#12141a")

bar.pack(pady=10)





def toggle_play():
    global clip_until
    clip_until = 0.0
    global is_playing
    if max(len(audio_data), len(vocal_data)) > 0:
        is_playing = not is_playing






def stop_play():

    global is_playing, play_idx

    is_playing = False

    play_idx = 0

    eng.reset_buffers()

    rta.ring.fill(0)







def toggle_pp():

    eng.params["ping_pong"] = not eng.params["ping_pong"]

    is_pp = eng.params["ping_pong"]

    pp_btn.config(

        text="PING-PONG: ON" if is_pp else "PING-PONG: OFF",

        bg="#00bbf9" if is_pp else "#252a37",

        fg="#0b0d12" if is_pp else "#ffffff"

    )



def toggle_byp():

    eng.params["bypass"] = not eng.params["bypass"]

    is_byp = eng.params["bypass"]

    b_btn.config(

        text="BYPASS: ON" if is_byp else "BYPASS: OFF",

        bg="#ff4d6d" if is_byp else "#252a37"

    )



def toggle_rec():

    global clip_until
    clip_until = 0.0

    global audio_data, vocal_data, play_idx, is_playing, capture_input
    if not rec.is_recording:
        if not capture_input:
            capture_input = True
            cap_btn.config(text="LIVE IN: ON", bg="#00f5d4", fg="#0b0d12")
            restart_stream()
        rec.chunks = []
        play_idx = 0
        eng.reset_buffers()
        if len(audio_data) > 0:
            is_playing = True
        rec.is_recording = True
        rec_btn.config(text="⏹ STOP REC", bg="#ff0055", fg="#ffffff")
        track_lbl.config(text="● RECORDING VOCAL + PLAYING BACKING TRACK..." if len(audio_data) > 0 else "● RECORDING SOLO VOCAL...")
    else:
        rec.is_recording = False
        is_playing = False
        rec_btn.config(text="● REC", bg="#252a37", fg="#ff4d6d")
        if rec.chunks:
            captured = np.vstack(rec.chunks).astype(np.float32)
            rec.chunks = []
            if capture_input and not is_blackhole_src:
                vocal_data = captured
                capture_input = False
                cap_btn.config(text="LIVE IN: OFF", bg="#252a37", fg="#ffffff")
                restart_stream()
            else:
                audio_data = captured
                vocal_data = np.zeros((0, 2), dtype=np.float32)
            total_len = max(len(audio_data), len(vocal_data))
            play_idx = 0
            eng.reset_buffers()
            seek_bar.config(to=max(1, total_len))
            seek_bar.set(0)
            time_lbl.config(text=f"00:00 / {fmt_time(total_len)}")
            track_lbl.config(text="✔ CAPTURED TAKE — ADJUST SYNC/GAIN LIVE & HIT '⏯ PLAY/PAUSE'!")



def fast_export():
    total_len = max(len(audio_data), len(vocal_data))
    if total_len == 0:
        return
    path = filedialog.asksaveasfilename(
        defaultextension=".wav",
        filetypes=[
            ("WAV 24-bit Stereo", "*.wav"),
            ("FLAC 24-bit Lossless", "*.flac"),
            ("MP3 Stereo", "*.mp3")
        ]
    )
    if not path:
        return

    track_lbl.config(text="⏳ RENDERING 24-BIT STEREO MASTER...")
    root.update_idletasks()
    eng.reset_buffers()
    shift = int((sync_ms / 1000.0) * eng.SAMPLE_RATE)
    m_scale = music_gain if len(vocal_data) > 0 else 1.0
    blocks = []

    for pos in range(0, total_len, eng.BLOCK_SIZE):
        m_blk = np.zeros((eng.BLOCK_SIZE, 2), dtype=np.float32)
        if pos < len(audio_data):
            sl = audio_data[pos : pos + eng.BLOCK_SIZE]
            m_blk[:len(sl)] = sl * m_scale

        v_blk = np.zeros((eng.BLOCK_SIZE, 2), dtype=np.float32)
        if len(vocal_data) > 0:
            v_start = pos - shift
            for i in range(eng.BLOCK_SIZE):
                idx = v_start + i
                if 0 <= idx < len(vocal_data):
                    v_blk[i] = vocal_data[idx] * vocal_gain

        wet_vocal = eng.process_block(v_blk)
        processed = eq.process_eq(np.tanh(wet_vocal + m_blk))
        blocks.append(processed)

    final_audio = np.vstack(blocks)[:total_len]
    subtype = "PCM_24" if path.lower().endswith((".wav", ".flac")) else None
    sf.write(path, final_audio, eng.SAMPLE_RATE, subtype=subtype)
    track_lbl.config(text=f"💾 EXPORTED: {path.split('/')[-1]}")



def save_kg_project():
    if len(audio_data) == 0 and len(vocal_data) == 0:
        return
    path = filedialog.asksaveasfilename(
        defaultextension=".kg",
        filetypes=[("GEM Karaoke Project", "*.kg")]
    )
    if not path:
        return
    meta = np.array([
        eng.params["delay_sec"], eng.params["feedback"], eng.params["mix"],
        vocal_gain, music_gain, float(sync_ms),
        eng.params["reverb_size"], eng.params["reverb_mix"], float(eng.params["ping_pong"])
    ], dtype=np.float32)
    v_mono = vocal_data[:, 0] if len(vocal_data) > 0 else np.zeros(0, dtype=np.float32)
    with open(path, "wb") as f:
        np.savez_compressed(
            f, vocal=v_mono, music=audio_data, meta=meta,
            lyrics=np.array("Saved from GEM Stereo Player 5"),
            preset=np.array("Manual Slider")
        )
    track_lbl.config(text=f"📦 SAVED .KG PROJECT: {os.path.basename(path)}")


def load_kg_project(path=None):
    global audio_data, vocal_data, play_idx, is_playing, clip_until
    if not path:
        path = filedialog.askopenfilename(filetypes=[("GEM Karaoke Project", "*.kg")])
    if not path:
        return
    with np.load(path, allow_pickle=False) as d:
        v_mono = d["vocal"]
        vocal_data = np.column_stack((v_mono, v_mono)).astype(np.float32) if len(v_mono) > 0 else np.zeros((0, 2), dtype=np.float32)
        audio_data = d["music"].astype(np.float32) if len(d["music"]) > 0 else np.zeros((0, 2), dtype=np.float32)
        meta = d["meta"]
        s_del.set(float(meta[0]))
        s_fb.set(float(meta[1]))
        s_mix.set(float(meta[2]))
        s_vgain.set(float(meta[3]))
        s_mgain.set(float(meta[4]))
        s_sync.set(int(meta[5]))
        if len(meta) >= 9:
            eng.params["reverb_size"] = float(meta[6])
            eng.params["reverb_mix"] = float(meta[7])
            eng.params["ping_pong"] = bool(meta[8] > 0.5)
            is_pp = eng.params["ping_pong"]
            pp_btn.config(
                text="PING-PONG: ON" if is_pp else "PING-PONG: OFF",
                bg="#00bbf9" if is_pp else "#252a37",
                fg="#0b0d12" if is_pp else "#ffffff"
            )

    total_len = max(len(audio_data), len(vocal_data))
    play_idx = 0
    is_playing = True
    clip_until = 0.0
    eng.reset_buffers()
    seek_bar.config(to=max(1, total_len))
    seek_bar.set(0)
    time_lbl.config(text=f"00:00 / {fmt_time(total_len)}")
    track_lbl.config(text=f"📂 PROJECT: {os.path.basename(path)}")




make_btn(bar, "📂 OPEN WAV/MP3", "#00f5d4", "#0b0d12", load_file).pack(side="left", padx=4)

make_btn(bar, "⏯ PLAY/PAUSE", "#252a37", "#ffffff", toggle_play).pack(side="left", padx=4)

make_btn(bar, "⏹ STOP", "#252a37", "#ffffff", stop_play).pack(side="left", padx=4)

make_btn(bar, "⏮ PREV", "#252a37", "#ffffff", lambda: play_path(pl.prev_track())).pack(side="left", padx=3)

make_btn(bar, "⏭ NEXT", "#252a37", "#ffffff", lambda: play_path(pl.next_track())).pack(side="left", padx=3)

make_btn(bar, "💾 EXPORT", "#38b000", "#ffffff", fast_export).pack(side="left", padx=4)

make_btn(bar, "📦 SAVE .KG", "#00bbf9", "#0b0d12", save_kg_project).pack(side="left", padx=3)
make_btn(bar, "📂 LOAD .KG", "#c77dff", "#0b0d12", load_kg_project).pack(side="left", padx=3)




pp_btn = make_btn(bar, "PING-PONG: OFF", "#252a37", "#ffffff", toggle_pp)

pp_btn.pack(side="left", padx=6)

b_btn = make_btn(bar, "BYPASS: OFF", "#252a37", "#ffffff", toggle_byp)

b_btn.pack(side="left", padx=4)

rec_btn = make_btn(bar, "● REC", "#252a37", "#ff4d6d", toggle_rec)

rec_btn.pack(side="left", padx=6)




def draw():
    global clip_until
    rta.draw()

    meter_cv.delete("all")


    meter_cv.delete("all")
    pk_l = float(np.max(np.abs(eng.scope_out[:, 0]))) if len(eng.scope_out) > 0 else 0.0
    pk_r = float(np.max(np.abs(eng.scope_out[:, 1]))) if len(eng.scope_out) > 0 else 0.0

    if pk_l >= 0.98 or pk_r >= 0.98:
        clip_until = time.time() + 1.5
    is_clip = time.time() < clip_until

    # Calibrated linear-amplitude dB scale ticks (-12, -6, -2.5, -0.4, 0.0 dB)
    for frac, txt, tcol in [
        (0.251, "-12", "#6c757d"),
        (0.501, "-6", "#00f5d4"),
        (0.750, "-2.5", "#ffd166"),
        (0.955, "-0.4", "#ff4d6d"),
        (1.000, "0dB", "#ff0055"),
    ]:
        tx = 22 + int(frac * 965)
        meter_cv.create_line(tx, 2, tx, 21, fill="#2b3040", width=1)
        meter_cv.create_text(tx, 26, text=txt, fill=tcol, font=("Consolas", 6, "bold"))

    for ch_idx, (lbl, pk) in enumerate([("L", pk_l), ("R", pk_r)]):
        y0 = 3 + ch_idx * 9
        meter_cv.create_text(10, y0 + 3, text=lbl, fill="#a0aab8", font=("Consolas", 7, "bold"))
        bar_w = int(min(1.0, pk) * 965)
        col = "#ff0055" if pk >= 0.95 else ("#ffd166" if pk >= 0.75 else "#00f5d4")
        if bar_w > 0:
            meter_cv.create_rectangle(22, y0, 22 + bar_w, y0 + 6, fill=col, outline="")

    db_val = 20 * np.log10(max(1e-5, max(pk_l, pk_r)))
    meter_cv.create_text(
        1023, 15,
        text="CLIP!" if is_clip else f"{db_val:+.1f}dB",
        fill="#ff0055" if is_clip else "#00f5d4",
        font=("Consolas", 8, "bold")
    )


    total = max(len(audio_data), len(vocal_data))
    if rec.is_recording:
        rec_samples = sum(len(c) for c in rec.chunks)
        time_lbl.config(text=f"● REC {fmt_time(rec_samples)} / {fmt_time(max(total, rec_samples))}", fg="#ff4d6d")
    elif total > 0:
        cur = int(seek_bar.get()) if is_seeking else play_idx
        if not is_seeking:
            seek_bar.set(cur)
        time_lbl.config(text=f"{fmt_time(cur)} / {fmt_time(total)}", fg="#00f5d4")
    else:
        time_lbl.config(text="00:00 / 00:00", fg="#00f5d4")



    root.after(33, draw)


stream = None


def start_stream():

    global stream, is_blackhole_src     

    sel = selected_dev_var.get()
    is_blackhole_src = "blackhole" in sel.lower()

    in_idx = int(sel.split(":")[0]) if ":" in sel else None

    if capture_input and in_idx is not None:

        in_info = sd.query_devices(in_idx)

        hostapi_info = sd.query_hostapis(in_info["hostapi"])

        out_idx = hostapi_info["default_output_device"]

        if out_idx < 0:

            out_idx = None

        in_ch = min(2, in_info["max_input_channels"])

        stream = sd.Stream(

            device=(in_idx, out_idx),

            samplerate=eng.SAMPLE_RATE,

            blocksize=eng.BLOCK_SIZE,

            channels=(in_ch, 2),

            dtype="float32",

            callback=player_callback,

            latency="high" if sys.platform == "win32" else None

        )

    else:

        stream = sd.OutputStream(

            samplerate=eng.SAMPLE_RATE,

            blocksize=eng.BLOCK_SIZE,

            channels=2,

            dtype="float32",

            callback=lambda outdata, frames, t, st: player_callback(None, outdata, frames, t, st),

            latency="high" if sys.platform == "win32" else None

        )

    stream.start()






def restart_stream():

    global stream

    if stream is not None:

        stream.stop()

        stream.close()

    start_stream()






start_stream()

draw()

root.mainloop()

if stream is not None:

    stream.stop()

    stream.close()

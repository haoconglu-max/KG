import sys
import os
import tkinter as tk
from tkinter import filedialog
from dsp_spectrum import SpectrumAnalyzer
import numpy as np
import sounddevice as sd
import soundfile as sf
import dsp_engine as eng
import dsp_eq as eq
import time as _time

is_live = True
is_recording = False
auto_mode = True        # <--- ADD THIS
is_playing = False
is_seeking = False
rec_chunks = []
captured_audio = np.zeros((0, 2), dtype=np.float32)
play_idx = 0
stream = None

peak_l = 0.0
peak_r = 0.0
clip_until = 0.0
silence_since = 0.0

# Keep Mac BlackHole untouched at -100 dB; use -72 dB on Windows for VB-Cable dither
SILENCE_THRESH = 1e-5 if sys.platform == "darwin" else 2.5e-4



def fmt_time(samples):
    sec = max(0, int(samples / eng.SAMPLE_RATE))
    return f"{sec // 60:02d}:{sec % 60:02d}"


def get_blackhole_and_inputs():
    hostapis = sd.query_hostapis()
    devs = []
    bh_default = None
    for idx, d in enumerate(sd.query_devices()):
        if d["max_input_channels"] > 0:
            api = hostapis[d["hostapi"]]["name"]
            if api in ("Core Audio", "Windows DirectSound", "Windows WASAPI"):
                label = f"{idx}: {d['name']}"
                devs.append(label)
                if "blackhole" in d["name"].lower() and bh_default is None:
                    bh_default = label
    return devs or ["No Input"], bh_default



def callback(indata, outdata, frames, time, status):
    global play_idx, is_playing, peak_l, peak_r, clip_until, silence_since
    blk = np.zeros((frames, 2), dtype=np.float32)

    if is_live and indata is not None and indata.size > 0:
        if indata.ndim == 1 or indata.shape[1] == 1:
            mono = indata.flatten()
            blk = np.column_stack((mono, mono))
        else:
            blk = indata[:, :2].copy()
    elif is_playing and len(captured_audio) > 0:
        end = play_idx + frames
        if end <= len(captured_audio):
            blk[:] = captured_audio[play_idx:end]
            play_idx = end
        else:
            rem = len(captured_audio) - play_idx
            blk[:rem] = captured_audio[play_idx:]
            play_idx = 0
            is_playing = False

    if blk.size > 0:
        peak_l = float(np.max(np.abs(blk[:, 0])))
        peak_r = float(np.max(np.abs(blk[:, 1])))
        if peak_l >= 0.98 or peak_r >= 0.98:
            clip_until = _time.time() + 1.5

    if is_recording and is_live:
        sig_pk = max(peak_l, peak_r)
        if auto_mode:
            # Auto-Arm & Auto-Stop using ultra-sensitive SILENCE_THRESH threshold
            if len(rec_chunks) == 0:
                if sig_pk > SILENCE_THRESH:       # Triggers at SILENCE_THRESH (any non-silent digital signal)
                    rec_chunks.append(blk.copy())
                    silence_since = 0.0
            else:
                rec_chunks.append(blk.copy())
                if sig_pk > SILENCE_THRESH:       # Keep recording down to SILENCE_THRESH digital silence
                    silence_since = 0.0
                elif silence_since == 0.0:
                    silence_since = _time.time()
        else:
            # Manual Mode: record immediately and never auto-stop
            rec_chunks.append(blk.copy())
            silence_since = 0.0


    processed = eq.process_eq(blk)
    # eng.scope_out = processed
    rta.push_audio(processed)

    outdata[:] = 0 if is_live else processed

    target = blk if is_live else processed
    if target.size > 0:
        peak_l = float(np.max(np.abs(target[:, 0])))
        peak_r = float(np.max(np.abs(target[:, 1])))
        if peak_l >= 0.98 or peak_r >= 0.98:
            clip_until = _time.time() + 1.5


root = tk.Tk()
root.title("GEM AIRPLAY // BlackHole 24-Bit 48kHz Hi-Fi Receiver & Recorder")
root.geometry("860x605")
root.configure(bg="#12141a")


def make_btn(parent, text, bg, fg, cmd, padx=10, pady=5):
    lbl = tk.Label(
        parent, text=text, bg=bg, fg=fg,
        font=("Consolas", 9, "bold"), padx=padx, pady=pady,
        relief="raised", bd=1, cursor="hand2"
    )
    lbl.bind("<Button-1>", lambda e: cmd())
    return lbl


tk.Label(root, text="📡 iPHONE AIRPLAY // BLACKHOLE 24-Bit 48kHz DECK", font=("Consolas", 13, "bold"), fg="#00f5d4", bg="#12141a").pack(pady=(10, 2))
status_lbl = tk.Label(root, text="● LIVE RECEIVING FROM BLACKHOLE — READY TO LISTEN OR REC", font=("Consolas", 9, "bold"), fg="#00bbf9", bg="#12141a")
status_lbl.pack(pady=(0, 6))

#scope = tk.Canvas(root, width=780, height=140, bg="#0b0d12", highlightthickness=1, highlightbackground="#2b3040")
#scope.pack(pady=4)

scope = tk.Canvas(root, width=780, height=140, bg="#0b0d12", highlightthickness=1, highlightbackground="#2b3040")
scope.pack(pady=4)
rta = SpectrumAnalyzer(scope, width=780, height=140)



# --- Pro Stereo Input Peak & Clip Meter (Click to Reset CLIP) ---
clip_until = 0.0
meter_cv = tk.Canvas(root, width=780, height=32, bg="#0b0d12", highlightthickness=1, highlightbackground="#2b3040", cursor="hand2")
meter_cv.bind("<Button-1>", lambda e: globals().update(clip_until=0.0))
meter_cv.pack(pady=(2, 4))



# --- Seek Bar + Timer (for auditioning captured tracks) ---
seek_row = tk.Frame(root, bg="#12141a")
seek_row.pack(fill="x", padx=30, pady=4)
seek_bar = tk.Scale(
    seek_row, from_=0, to=100, orient="horizontal", length=660, showvalue=False,
    bg="#12141a", troughcolor="#0b0d12", activebackground="#00f5d4", highlightthickness=0
)
seek_bar.bind("<ButtonPress-1>", lambda e: globals().update(is_seeking=True))
seek_bar.bind("<ButtonRelease-1>", lambda e: globals().update(play_idx=int(seek_bar.get()), is_seeking=False))
seek_bar.pack(side="left")
time_lbl = tk.Label(seek_row, text="LIVE", font=("Consolas", 10, "bold"), fg="#00f5d4", bg="#12141a")
time_lbl.pack(side="right")

# --- Master Volume ---
vol_row = tk.Frame(root, bg="#1a1d26", pady=5)
vol_row.pack(fill="x", padx=30, pady=4)
tk.Label(vol_row, text="🔊 MASTER VOL", width=14, anchor="w", font=("Consolas", 10, "bold"), fg="#ffd166", bg="#1a1d26").pack(side="left", padx=8)
s_vol = tk.Scale(
    vol_row, from_=0.00, to=4.00, resolution=0.01, orient="horizontal", length=600,
    bg="#1a1d26", fg="#ffd166", troughcolor="#0b0d12", highlightthickness=0,
    command=lambda v: setattr(eq, "master_vol", float(v))
)
s_vol.set(eq.master_vol)
s_vol.pack(side="right", padx=8)

# --- 10-Band Speaker EQ ---
eq_frame = tk.Frame(root, bg="#1a1d26", pady=6)
eq_frame.pack(fill="x", padx=30, pady=4)
tk.Label(eq_frame, text="SPEAKER EQ\n(±12 dB)", font=("Consolas", 9, "bold"), fg="#00bbf9", bg="#1a1d26", width=11).pack(side="left", padx=6)
eq_sliders = []
for idx, freq in enumerate(eq.BANDS):
    col = tk.Frame(eq_frame, bg="#1a1d26")
    col.pack(side="left", expand=True)
    lbl = f"{freq}Hz" if freq < 1000 else f"{freq/1000:.1f}k"
    s = tk.Scale(
        col, from_=12.0, to=-12.0, resolution=0.5, orient="vertical", length=85,
        bg="#1a1d26", fg="#00f5d4", troughcolor="#0b0d12", highlightthickness=0,
        command=lambda v, i=idx: eq.update_band(i, v, eng.SAMPLE_RATE)
    )
    s.set(0.0)
    s.pack()
    tk.Label(col, text=lbl, font=("Consolas", 8, "bold"), fg="#a0aab8", bg="#1a1d26").pack()
    eq_sliders.append(s)

make_btn(eq_frame, "FLAT", "#252a37", "#00f5d4", lambda: (eq.reset_flat(), [s.set(0.0) for s in eq_sliders]), padx=8, pady=8).pack(side="right", padx=8)

# --- Input Selector & Transport Bar ---
ctrl = tk.Frame(root, bg="#12141a")
ctrl.pack(pady=10)

dev_names, bh_dev = get_blackhole_and_inputs()
dev_var = tk.StringVar(value=bh_dev or dev_names[0])


def restart_stream():
    global stream
    if stream is not None:
        stream.stop()
        stream.close()
    sel = dev_var.get()
    in_idx = int(sel.split(":")[0]) if ":" in sel else None


    if is_live and in_idx is not None:
        info = sd.query_devices(in_idx)
        stream = sd.InputStream(
            device=in_idx,
            samplerate=eng.SAMPLE_RATE,
            blocksize=eng.BLOCK_SIZE,
            channels=min(2, info["max_input_channels"]),
            dtype="float32",
            callback=lambda indata, f, t, s: callback(indata, np.zeros((f, 2), dtype=np.float32), f, t, s)
        )


    else:
        spk_idx = None
        for idx, d in enumerate(sd.query_devices()):
            if d["max_output_channels"] >= 2 and sd.query_hostapis(d["hostapi"])["name"] == "Core Audio":
                nm = d["name"].lower()
                if "blackhole" not in nm and "multi-output" not in nm:
                    spk_idx = idx
                    break
        stream = sd.OutputStream(
            device=spk_idx,
            samplerate=eng.SAMPLE_RATE,
            blocksize=eng.BLOCK_SIZE,
            channels=2,
            dtype="float32",
            callback=lambda out, f, t, s: callback(None, out, f, t, s)
        )



    stream.start()


def toggle_live():
    global is_live, is_playing
    is_live = not is_live
    if is_live:
        is_playing = False
        live_btn.config(text="📡 AIRPLAY: LIVE", bg="#00f5d4", fg="#0b0d12")
        status_lbl.config(text="● LIVE RECEIVING FROM BLACKHOLE", fg="#00bbf9")
    else:
        live_btn.config(text="📡 AIRPLAY: OFF", bg="#252a37", fg="#ffffff")
        status_lbl.config(text="DECK MODE — HIT '⏯ PLAY' TO AUDITION & SCULPT EQ", fg="#a0aab8")
    restart_stream()



def toggle_auto():
    global auto_mode, silence_since
    auto_mode = not auto_mode
    silence_since = 0.0
    if auto_mode:
        auto_btn.config(text="🤖 AUTO: ON", bg="#00bbf9", fg="#0b0d12")
    else:
        auto_btn.config(text="✋ MANUAL", bg="#ffd166", fg="#0b0d12")



def toggle_rec():
    global is_recording, is_live, captured_audio, play_idx, is_playing, silence_since


    if not is_recording:
        if not is_live:
            toggle_live()
        rec_chunks.clear()
        silence_since = 0.0
        is_recording = True
        rec_btn.config(text="⏹ STOP REC", bg="#ff0055", fg="#ffffff")
        status_lbl.config(text="● RECORDING DRY iPHONE AIRPLAY STREAM...", fg="#ff4d6d")
    else:
        is_recording = False
        rec_btn.config(text="● REC", bg="#252a37", fg="#ff4d6d")
        if rec_chunks:
            captured_audio = np.vstack(rec_chunks).astype(np.float32)


            # --- Prepend 0.5s silence & preserve subtle tail down to -100 dB --- #
            #nz = np.where(np.max(np.abs(captured_audio), axis=1) > 1e-5)[0]
            nz = np.where(np.max(np.abs(captured_audio), axis=1) > SILENCE_THRESH)[0]

            if len(nz) > 0:
                lead_in = np.zeros((int(0.5 * eng.SAMPLE_RATE), 2), dtype=np.float32)
                tail_end = min(len(captured_audio), nz[-1] + 1 + int(0.5 * eng.SAMPLE_RATE))
                captured_audio = np.vstack((lead_in, captured_audio[:tail_end]))




            rec_chunks.clear()
            play_idx = 0
            is_playing = False
            seek_bar.config(to=max(1, len(captured_audio)))
            seek_bar.set(0)
            is_live = False
            live_btn.config(text="📡 AIRPLAY: OFF", bg="#252a37", fg="#ffffff")
            restart_stream()
            status_lbl.config(text=f"✔ CAPTURED {fmt_time(len(captured_audio))} DRY — AUDITION & TUNE EQ OR EXPORT!", fg="#00f5d4")


def toggle_play():
    global is_playing, is_live
    if len(captured_audio) == 0:
        return
    if is_live:
        is_live = False
        live_btn.config(text="📡 AIRPLAY: OFF", bg="#252a37", fg="#ffffff")
        restart_stream()
    is_playing = not is_playing


def load_track():
    global captured_audio, play_idx, is_playing, is_live, is_recording, clip_until
    path = filedialog.askopenfilename(
        filetypes=[("Audio Files", "*.wav *.mp3 *.flac *.ogg *.aiff *.aif")]
    )
    if not path:
        return

    if is_recording:
        toggle_rec()

    data, fs = sf.read(path, dtype="float32", always_2d=True)
    if data.shape[-1] == 1:
        data = np.column_stack((data[:, 0], data[:, 0]))
    else:
        data = data[:, :2]

    if fs != eng.SAMPLE_RATE:
        from math import gcd
        from scipy.signal import resample_poly
        g = gcd(int(eng.SAMPLE_RATE), int(fs))
        data = resample_poly(data, int(eng.SAMPLE_RATE) // g, int(fs) // g, axis=0).astype(np.float32)

    captured_audio = data
    play_idx = 0
    clip_until = 0.0
    is_live = False
    is_playing = True
    live_btn.config(text="📡 AIRPLAY: OFF", bg="#252a37", fg="#ffffff")
    restart_stream()

    seek_bar.config(to=max(1, len(captured_audio)))
    seek_bar.set(0)
    time_lbl.config(text=f"00:00/{fmt_time(len(captured_audio))}", fg="#00f5d4")
    status_lbl.config(text=f"📂 LOADED: {os.path.basename(path)} — TUNE EQ & EXPORT!", fg="#00f5d4")


def export_capture():
    if len(captured_audio) == 0:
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
    status_lbl.config(text="⏳ MASTERING WITH CURRENT EQ & EXPORTING...", fg="#ffd166")
    root.update_idletasks()
    out_blocks = [
        eq.process_eq(captured_audio[i:i + eng.BLOCK_SIZE].copy())
        for i in range(0, len(captured_audio), eng.BLOCK_SIZE)
    ]
    final_audio = np.vstack(out_blocks)[:len(captured_audio)]
    sf.write(path, final_audio, eng.SAMPLE_RATE, subtype="PCM_24" if path.lower().endswith((".wav", ".flac")) else None)
    status_lbl.config(text=f"💾 MASTER SAVED: {os.path.basename(path)}", fg="#38b000")


dev_menu = tk.OptionMenu(ctrl, dev_var, *dev_names, command=lambda _: restart_stream())
dev_menu.config(bg="#252a37", fg="#ffffff", font=("Consolas", 8, "bold"), highlightthickness=0, bd=0, width=26)
dev_menu["menu"].config(bg="#252a37", fg="#ffffff", font=("Consolas", 8))
dev_menu.pack(side="left", padx=4)

live_btn = make_btn(ctrl, "📡 AIRPLAY: LIVE", "#00f5d4", "#0b0d12", toggle_live)
live_btn.pack(side="left", padx=4)
auto_btn = make_btn(ctrl, "🤖 AUTO: ON", "#00bbf9", "#0b0d12", toggle_auto)
auto_btn.pack(side="left", padx=4)
rec_btn = make_btn(ctrl, "● REC", "#252a37", "#ff4d6d", toggle_rec)
rec_btn.pack(side="left", padx=4)
make_btn(ctrl, "⏯ PLAY", "#252a37", "#ffffff", toggle_play).pack(side="left", padx=4)
#make_btn(ctrl, "💾 EXPORT", "#38b000", "#ffffff", export_capture).pack(side="left", padx=4)
make_btn(ctrl, "📂 LOAD", "#c77dff", "#0b0d12", load_track).pack(side="left", padx=4)
make_btn(ctrl, "💾 EXPORT", "#38b000", "#ffffff", export_capture).pack(side="left", padx=4)



def draw():

    is_clip = _time.time() < clip_until
    rta.draw()

    meter_cv.delete("all")
    for frac, txt, tcol in [
        (0.251, "-12", "#6c757d"),
        (0.501, "-6", "#00f5d4"),
        (0.750, "-2.5", "#ffd166"),
        (0.955, "-0.4", "#ff4d6d"),
        (1.000, "0dB", "#ff0055"),
    ]:
        tx = 22 + int(frac * 695)
        meter_cv.create_line(tx, 2, tx, 21, fill="#2b3040", width=1)
        meter_cv.create_text(tx, 26, text=txt, fill=tcol, font=("Consolas", 6, "bold"))

    for ch_idx, (lbl, pk) in enumerate([("L", peak_l), ("R", peak_r)]):
        y0 = 3 + ch_idx * 9
        meter_cv.create_text(10, y0 + 3, text=lbl, fill="#a0aab8", font=("Consolas", 7, "bold"))
        bar_w = int(min(1.0, pk) * 695)
        col = "#ff0055" if pk >= 0.95 else ("#ffd166" if pk >= 0.75 else "#00f5d4")
        if bar_w > 0:
            meter_cv.create_rectangle(22, y0, 22 + bar_w, y0 + 6, fill=col, outline="")

    meter_cv.create_text(
        750, 15,
        text="CLIP!" if is_clip else f"{20 * np.log10(max(1e-5, max(peak_l, peak_r))):+.1f}dB",
        fill="#ff0055" if is_clip else "#00f5d4",
        font=("Consolas", 8, "bold")
    )



    if is_recording:

        if auto_mode and len(rec_chunks) == 0:
            time_lbl.config(text="● ARMED", fg="#ffd166")
            status_lbl.config(text="● ARMED — START AIRPLAY & PLAY SONG ON IPHONE...", fg="#ffd166")
        else:
            time_lbl.config(text=f"● REC {fmt_time(sum(len(c) for c in rec_chunks))}", fg="#ff4d6d")
            status_lbl.config(text="● RECORDING DRY iPHONE AIRPLAY STREAM...", fg="#ff4d6d")



            if auto_mode and silence_since > 0.0 and (_time.time() - silence_since) > 2.0:
                toggle_rec()

    elif is_live:
        time_lbl.config(text="LIVE", fg="#00f5d4")
    elif len(captured_audio) > 0:
        cur = int(seek_bar.get()) if is_seeking else play_idx
        if not is_seeking:
            seek_bar.set(cur)
        time_lbl.config(text=f"{fmt_time(cur)}/{fmt_time(len(captured_audio))}", fg="#00f5d4")

 


    root.after(33, draw)


restart_stream()
draw()
root.mainloop()
if stream is not None:
    stream.stop()
    stream.close()

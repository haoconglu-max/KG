import os
import sys

if sys.platform == "win32":
    try:
        import ctypes
        ctypes.windll.kernel32.SetPriorityClass(ctypes.windll.kernel32.GetCurrentProcess(), 0x00000080)  # HIGH_PRIORITY_CLASS
    except Exception:
        pass

import time
import tkinter as tk


# --- Unified button format for Win and Mac --- #
if sys.platform == "darwin":
    class FlatButton(tk.Label):
        def __init__(self, master=None, **kw):
            self._cmd = kw.pop("command", None)
            kw.pop("activebackground", None)
            kw.pop("activeforeground", None)
            kw.setdefault("cursor", "hand2")
            kw.setdefault("padx", 4)
            super().__init__(master, **kw)
            self.bind("<Button-1>", self._on_click)
            self.bind("<Enter>", lambda e: self.config(relief=tk.GROOVE))
            self.bind("<Leave>", lambda e: self.config(relief=tk.FLAT))

        def _on_click(self, _event):
            if self._cmd:
                self._cmd()

        def config(self, cnf=None, **kw):
            if "command" in kw:
                self._cmd = kw.pop("command")
            return super().config(cnf, **kw)

        configure = config

    tk.Button = FlatButton


from tkinter import filedialog, messagebox, scrolledtext
import numpy as np
import sounddevice as sd
import dsp_engine as eng
import dsp_multitrack as mt
import dsp_eq as eq
from dsp_spectrum import SpectrumAnalyzer



eng.params["dither_on"] = False
eng.params["bit_depth"] = 24

is_seeking = False
auto_scroll = True
clip_until = 0.0
is_seeking = False
auto_scroll = True
clip_until = 0.0
rec_start_idx = 0     # Tracks where on the timeline your recording began
music_ended_at = 0.0

rec_start_idx = 0     # Tracks where on the timeline your recording began
rec_max_idx = 0       # Tracks the furthest sample recorded so trailing silence can be trimmed
music_ended_at = 0.0


def fmt_time(samples):
    sec = max(0, int(samples / eng.SAMPLE_RATE))
    return f"{sec // 60:02d}:{sec % 60:02d}"

"""
root = tk.Tk()
root.title("GEM KG9 // 24-Bit 48kHz Stereo Karaoke & DSP Studio 🎤✨")
root.geometry("1500x860+0+1")
root.configure(bg="#12141a")
root.resizable(False, False)
"""


root = tk.Tk()
root.title("GEM KG9 // 24-Bit 48kHz Stereo Karaoke & DSP Studio 🎤✨")
root.configure(bg="#12141a")

# Fit safely inside screen bounds on both MacBook and Windows monitors
sw, sh = root.winfo_screenwidth(), root.winfo_screenheight()
w, h = min(1500, sw - 20), min(860, sh - 60)
root.geometry(f"{w}x{h}+10+25")
root.minsize(w, h)
root.update_idletasks()
if sys.platform != "darwin":
    root.resizable(False, False)




# --- 1. RIGHT PANEL FIRST (500px locked width) ---
right_panel = tk.Frame(root, width=500, bg="#1a1d26")
right_panel.pack(side=tk.RIGHT, fill=tk.Y, padx=(6, 12), pady=10)
right_panel.pack_propagate(False)

# --- 2. LEFT PANEL: WIDESCREEN LYRICS TELEPROMPTER ---
left_panel = tk.Frame(root, bg="#12141a")
left_panel.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=(12, 6), pady=10)

lyric_frame = tk.LabelFrame(
    left_panel, text="📖 Teleprompter / Lyrics Display",
    font=("Arial", 11, "bold"), fg="#00f5d4", bg="#12141a"
)
lyric_frame.pack(fill=tk.BOTH, expand=True)

lyric_display = scrolledtext.ScrolledText(
    lyric_frame, font=("Arial", 36, "bold"), bg="#00008B", fg="#ffffff",
    wrap=tk.WORD, selectbackground="#424242", insertbackground="white"
)
lyric_display.pack(fill=tk.BOTH, expand=True, padx=8, pady=8)
lyric_display.tag_configure("center", justify="center")
lyric_display.insert(
    tk.END,
    "🎵 No song track loaded.\n\nLoad a WAV or MP3 track to auto-load matching lyrics (.txt) in the same folder!",
    "center"
)
lyric_display.config(state=tk.DISABLED)

# --- RIGHT PANEL CONTROLS ---
status_lbl = tk.Label(right_panel, text="🎤 Ready! Load a track or hit '● Rec Take'", font=("Consolas", 10, "bold"), fg="#00f5d4", bg="#1a1d26")
status_lbl.pack(pady=(8, 4))

scope = tk.Canvas(right_panel, width=468, height=105, bg="#0b0d12", highlightthickness=1, highlightbackground="#2b3040")
scope.pack(pady=(3, 1))
rta = SpectrumAnalyzer(scope, width=468, height=105)

meter_cv = tk.Canvas(right_panel, width=468, height=30, bg="#0b0d12", highlightthickness=1, highlightbackground="#2b3040", cursor="hand2")
meter_cv.bind("<Button-1>", lambda e: globals().update(clip_until=0.0))
meter_cv.pack(pady=(1, 3))

track_lbl = tk.Label(right_panel, text="No background music loaded.", font=("Arial", 9, "italic"), fg="#a0aab8", bg="#1a1d26")
track_lbl.pack(pady=2)

# Interactive Seek Bar + Digital Clock
seek_row = tk.Frame(right_panel, bg="#1a1d26")
seek_row.pack(fill="x", padx=14, pady=2)



def on_seek_rel(e):
    global is_seeking
    target = (int(seek_bar.get()) // eng.BLOCK_SIZE) * eng.BLOCK_SIZE
    mt.seek_target = target
    is_seeking = False




seek_bar = tk.Scale(
    seek_row, from_=0, to=100, orient="horizontal", length=275, showvalue=False,
    bg="#1a1d26", troughcolor="#0b0d12", activebackground="#00f5d4", highlightthickness=0
)
seek_bar.bind("<ButtonPress-1>", lambda e: globals().update(is_seeking=True))
seek_bar.bind("<ButtonRelease-1>", on_seek_rel)
seek_bar.pack(side="left")

time_lbl = tk.Label(seek_row, text="00:00/00:00", font=("Consolas", 11, "bold"), bg="#0b0d12", fg="#00e676", padx=6, relief=tk.SUNKEN)
time_lbl.pack(side="right")


def add_slider(label, frm, to, res, init_val, cb, color="#00f5d4"):
    row = tk.Frame(right_panel, bg="#1a1d26")
    row.pack(fill="x", padx=14, pady=2)  # Changed from pady=2 to pady=0 (saves 32px!)
    tk.Label(row, text=label, width=15, anchor="w", font=("Consolas", 9, "bold"), fg=color, bg="#1a1d26").pack(side="left")
    s = tk.Scale(
        row, from_=frm, to=to, resolution=res, orient="horizontal", length=265,
        bg="#1a1d26", fg=color, troughcolor="#0b0d12", highlightthickness=0, command=cb
    )
    s.set(init_val)
    s.pack(side="right")
    return s


add_slider("Vocal Sync(ms):", -1000, 1000, 5, mt.sync_ms, lambda v: setattr(mt, "sync_ms", int(float(v))), color="#f15bb5")
add_slider("Voice Vol:", 0.00, 3.00, 0.02, mt.vocal_gain, lambda v: setattr(mt, "vocal_gain", float(v)))
add_slider("Music Vol:", 0.00, 1.50, 0.02, mt.music_gain, lambda v: setattr(mt, "music_gain", float(v)))

s_delay  = add_slider("Echo Delay (s):", 0.03, 1.40, 0.01, eng.params["delay_sec"], lambda v: eng.params.update({"delay_sec": float(v)}))
s_fb     = add_slider("Echo Feedback:", 0.00, 0.90, 0.01, eng.params["feedback"], lambda v: eng.params.update({"feedback": float(v)}))
s_mix    = add_slider("Echo Wet/Dry:", 0.00, 1.00, 0.01, eng.params["mix"], lambda v: eng.params.update({"mix": float(v)}))
s_rvsize = add_slider("Reverb Size:", 0.00, 1.00, 0.02, eng.params["reverb_size"], lambda v: eng.params.update({"reverb_size": float(v)}), color="#c77dff")
s_rvmix  = add_slider("Reverb Mix:", 0.00, 1.00, 0.02, eng.params["reverb_mix"], lambda v: eng.params.update({"reverb_mix": float(v)}), color="#c77dff")



def load_track():
    path = filedialog.askopenfilename(filetypes=[("Audio Files", "*.wav *.mp3 *.flac *.ogg *.aiff *.aif")])
    if not path:
        return
    total = mt.load_audio(path)
    seek_bar.config(to=max(1, total))
    seek_bar.set(0)
    time_lbl.config(text=f"00:00/{fmt_time(total)}")
    track_lbl.config(text=f"Loaded: {os.path.basename(path)}", fg="#00f5d4")

    base_path, _ = os.path.splitext(path)
    txt_path = base_path + ".txt"
    lyric_display.config(state=tk.NORMAL)
    lyric_display.delete("1.0", tk.END)
    if os.path.exists(txt_path):
        with open(txt_path, "r", encoding="utf-8", errors="ignore") as f:
            lyric_display.insert(tk.END, f.read(), "center")
        status_lbl.config(text="📖 Lyrics matched and loaded!", fg="#00f5d4")
    else:
        lyric_display.insert(tk.END, f"⚠️ No matching lyrics file found:\n[{os.path.basename(txt_path)}]", "center")
        status_lbl.config(text="🎵 Track loaded (no .txt lyrics found).", fg="#f15bb5")
    lyric_display.config(state=tk.DISABLED)



def clear_track():
    global clip_until, rec_start_idx
    clip_until = 0.0
    rec_start_idx = 0
    mt.music_data = np.zeros((0, 2), dtype=np.float32)
    # ... keep the rest of clear_track() as is
    
    #mt.music_data = np.zeros((0, 2), dtype=np.float32)
    mt.vocal_take = np.zeros((0, 2), dtype=np.float32)
    mt.rec_chunks = []
    mt.play_idx = 0
    mt.is_paused = False
    mt.mode = "IDLE"
    eng.reset_buffers()
    rta.ring.fill(0)
    seek_bar.config(to=100)
    seek_bar.set(0)
    time_lbl.config(text="00:00/00:00")
    track_lbl.config(text="No background music loaded.", fg="#a0aab8")
    status_lbl.config(text="🧹 Studio cleared! Ready for a fresh track or vocal take.", fg="#00f5d4")
    lyric_display.config(state=tk.NORMAL)
    lyric_display.delete("1.0", tk.END)
    lyric_display.insert(tk.END, "🎵 No song track loaded.", "center")
    lyric_display.config(state=tk.DISABLED)


def clear_vocal():
    global clip_until, rec_start_idx, rec_max_idx, music_ended_at
    clip_until = 0.0
    rec_start_idx = 0
    rec_max_idx = 0
    music_ended_at = 0.0
    mt.vocal_take = np.zeros((0, 2), dtype=np.float32)
    mt.rec_chunks = []
    mt.play_idx = 0
    mt.is_paused = False
    mt.mode = "IDLE"
    mt.seek_target = None
    eng.reset_buffers()
    rta.ring.fill(0)
    total = len(mt.music_data)
    seek_bar.config(to=max(1, total) if total > 0 else 100)
    seek_bar.set(0)
    time_lbl.config(text=f"00:00/{fmt_time(total)}")
    pause_btn.config(text="⏸ Pause", bg="#252a37", fg="#ffffff")
    status_lbl.config(text="🧹 Vocal take cleared! Backing track kept.", fg="#00f5d4")



def start_rec():
    global clip_until, rec_start_idx, rec_max_idx, music_ended_at
    clip_until = 0.0
    music_ended_at = 0.0
    mt.rec_chunks = []
    start_pos = (int(seek_bar.get()) // eng.BLOCK_SIZE) * eng.BLOCK_SIZE
    rec_start_idx = start_pos
    rec_max_idx = start_pos
    mt.prepare_vocal_buffer(max(len(mt.music_data) + eng.SAMPLE_RATE * 5, start_pos + eng.SAMPLE_RATE * 60))
    mt.play_idx = start_pos
    mt.seek_target = None
    eng.reset_buffers()
    mt.mode = "REC"
    status_lbl.config(text=f"● REC {fmt_time(start_pos)} (from {fmt_time(rec_start_idx)})", fg="#ff4d6d")


def stop_action():
    global music_ended_at
    if mt.mode == "REC":
        if len(mt.music_data) > 0:
            max_v = len(mt.music_data) + eng.SAMPLE_RATE
            mt.vocal_take = mt.vocal_take[:max_v]
        else:
            end_v = min(len(mt.vocal_take), max(rec_max_idx, mt.play_idx) + int(eng.SAMPLE_RATE * 0.2))
            mt.vocal_take = mt.vocal_take[:end_v]

        total = len(mt.music_data) if len(mt.music_data) > 0 else len(mt.vocal_take)
        seek_bar.config(to=max(1, total))
        seek_bar.set(0)
        time_lbl.config(text=f"00:00/{fmt_time(total)}")
        status_lbl.config(text="✔ Vocal take saved cleanly! Hit '▶ Play'", fg="#00f5d4")
    else:
        status_lbl.config(text="⏹ Stopped.", fg="#a0aab8")
    mt.mode = "IDLE"
    mt.is_paused = False
    mt.play_idx = 0
    music_ended_at = 0.0
    mt.seek_target = None
    eng.reset_buffers()
    rta.ring.fill(0)
    pause_btn.config(text="⏸ Pause", bg="#252a37", fg="#ffffff")



def start_play():
    global clip_until
    clip_until = 0.0
    if len(mt.music_data) > 0 or len(mt.vocal_take) > 0:
        mt.is_paused = False
        mt.mode = "PLAY"
        pause_btn.config(text="⏸ Pause", bg="#252a37", fg="#ffffff")
        status_lbl.config(text="▶ Playing synced mix (drag seek or sync live!)", fg="#00bbf9")


def toggle_pause():
    if mt.mode != "PLAY":
        return
    mt.is_paused = not mt.is_paused
    if mt.is_paused:
        pause_btn.config(text="▶ Resume", bg="#ffd166", fg="#0b0d12")
        status_lbl.config(text="⏸ Playback paused...", fg="#ffd166")
    else:
        pause_btn.config(text="⏸ Pause", bg="#252a37", fg="#ffffff")
        status_lbl.config(text="▶ Resumed playing mix...", fg="#00bbf9")


def toggle_mon():
    mt.mic_monitor = not mt.mic_monitor
    mon_btn.config(text=f"Mon: {'ON' if mt.mic_monitor else 'Mute'}", bg="#00bbf9" if mt.mic_monitor else "#252a37", fg="#0b0d12" if mt.mic_monitor else "#ffffff")


def toggle_pp():
    eng.params["ping_pong"] = not eng.params["ping_pong"]
    pp_btn.config(text=f"PingPong: {'ON' if eng.params['ping_pong'] else 'OFF'}", bg="#00bbf9" if eng.params["ping_pong"] else "#252a37", fg="#0b0d12" if eng.params["ping_pong"] else "#ffffff")


def toggle_byp():
    eng.params["bypass"] = not eng.params["bypass"]
    b_btn.config(text=f"FX: {'OFF' if eng.params['bypass'] else 'ON'}", bg="#ff4d6d" if eng.params["bypass"] else "#252a37")


def toggle_scroll():
    global auto_scroll
    auto_scroll = not auto_scroll
    scr_btn.config(
        text=f"Scroll: {'ON' if auto_scroll else 'OFF'}",
        bg="#00f5d4" if auto_scroll else "#252a37",
        fg="#0b0d12" if auto_scroll else "#ffffff"
    )



def export_mix():
    if len(mt.music_data) == 0 and len(mt.vocal_take) == 0:
        messagebox.showinfo("Empty Studio", "Load a track and record a vocal take first!")
        return
    path = filedialog.asksaveasfilename(
        defaultextension=".wav",
        filetypes=[
            ("WAV 24-bit Stereo", "*.wav"),
            ("FLAC 24-bit Lossless", "*.flac"),
            ("MP3 Stereo", "*.mp3")
        ]
    )
    if path:
        mt.render_export(path)
        status_lbl.config(text=f"💾 Saved: {os.path.basename(path)}", fg="#38b000")


def save_kg_project():
    if len(mt.music_data) == 0 and len(mt.vocal_take) == 0:
        messagebox.showinfo("Empty Project", "Load a track or record a vocal take first!")
        return
    path = filedialog.asksaveasfilename(defaultextension=".kg", filetypes=[("GEM Karaoke Project", "*.kg")])
    if not path:
        return
    lyrics_txt = lyric_display.get("1.0", tk.END).strip()
    meta = np.array([
        eng.params["delay_sec"], eng.params["feedback"], eng.params["mix"],
        mt.vocal_gain, mt.music_gain, float(mt.sync_ms),
        eng.params["reverb_size"], eng.params["reverb_mix"], float(eng.params["ping_pong"])
    ], dtype=np.float32)
    v_mono = mt.vocal_take[:, 0] if len(mt.vocal_take) > 0 else np.zeros(0, dtype=np.float32)
    with open(path, "wb") as f:
        np.savez_compressed(f, vocal=v_mono, music=mt.music_data, meta=meta, lyrics=np.array(lyrics_txt), preset=np.array("Manual Slider 🎛️"))
    status_lbl.config(text=f"📦 Saved .kg project: {os.path.basename(path)}", fg="#00bbf9")


def load_kg_project():
    path = filedialog.askopenfilename(filetypes=[("GEM Karaoke Project", "*.kg")])
    if not path:
        return
    with np.load(path, allow_pickle=False) as d:
        v_mono = d["vocal"]
        mt.vocal_take = np.column_stack((v_mono, v_mono)).astype(np.float32) if len(v_mono) > 0 else np.zeros((0, 2), dtype=np.float32)
        mt.music_data = d["music"] if len(d["music"]) > 0 else np.zeros((0, 2), dtype=np.float32)
        meta = d["meta"]
        s_delay.set(float(meta[0]))
        s_fb.set(float(meta[1]))
        s_mix.set(float(meta[2]))
        mt.vocal_gain = float(meta[3])
        mt.music_gain = float(meta[4])
        mt.sync_ms = int(meta[5])
        if len(meta) >= 9:
            s_rvsize.set(float(meta[6]))
            s_rvmix.set(float(meta[7]))
            eng.params["ping_pong"] = bool(meta[8] > 0.5)
            pp_btn.config(
                text=f"PingPong: {'ON' if eng.params['ping_pong'] else 'OFF'}",
                bg="#00bbf9" if eng.params["ping_pong"] else "#252a37",
                fg="#0b0d12" if eng.params["ping_pong"] else "#ffffff"
            )

        lyric_display.config(state=tk.NORMAL)
        lyric_display.delete("1.0", tk.END)
        lyric_display.insert(tk.END, str(d["lyrics"]), "center")
        lyric_display.config(state=tk.DISABLED)

    total = max(len(mt.music_data), len(mt.vocal_take))
    mt.play_idx = 0
    mt.mode = "IDLE"
    eng.reset_buffers()
    seek_bar.config(to=max(1, total))
    seek_bar.set(0)
    time_lbl.config(text=f"00:00/{fmt_time(total)}")
    track_lbl.config(text=f"Project: {os.path.basename(path)}", fg="#00f5d4")
    status_lbl.config(text="📂 .kg Project loaded! Hit '▶ Play' to remix live!", fg="#00f5d4")


# --- THREE CLEAN BUTTON ROWS --- #
btn_cfg = {"font": ("Arial", 9, "bold"), "width": 8, "pady": 4, "bd": 0, "cursor": "hand2"}

row1 = tk.Frame(right_panel, bg="#1a1d26")
row1.pack(pady=(10, 4))
tk.Button(row1, text="🎵 Load", bg="#00f5d4", fg="#0b0d12", command=load_track, **btn_cfg).grid(row=0, column=0, padx=2)
tk.Button(row1, text="❌ All", bg="#252a37", fg="#ffffff", command=clear_track, **btn_cfg).grid(row=0, column=1, padx=2)
tk.Button(row1, text="❌ Vocal", bg="#252a37", fg="#ffd166", command=clear_vocal, **btn_cfg).grid(row=0, column=2, padx=2)
tk.Button(row1, text="🎤 Rec", bg="#ff0055", fg="#ffffff", command=start_rec, **btn_cfg).grid(row=0, column=3, padx=2)
tk.Button(row1, text="⏹ Stop", bg="#252a37", fg="#ffffff", command=stop_action, **btn_cfg).grid(row=0, column=4, padx=2)


row2 = tk.Frame(right_panel, bg="#1a1d26")
row2.pack(pady=4)
b2_cfg = {"font": ("Arial", 8, "bold"), "width": 9, "pady": 5, "bd": 0, "cursor": "hand2"}
tk.Button(row2, text="▶ Play", bg="#00bbf9", fg="#0b0d12", command=start_play, **b2_cfg).grid(row=0, column=0, padx=2)
pause_btn = tk.Button(row2, text="⏸ Pause", bg="#252a37", fg="#ffffff", command=toggle_pause, **b2_cfg)
pause_btn.grid(row=0, column=1, padx=2)
mon_btn = tk.Button(row2, text="Mon:Mute", bg="#252a37", fg="#ffffff", command=toggle_mon, **b2_cfg)
mon_btn.grid(row=0, column=2, padx=2)
b2_no_w = {k: v for k, v in b2_cfg.items() if k != "width"}
pp_btn = tk.Button(row2, text="PingPong: OFF", width=13, bg="#252a37", fg="#ffffff", command=toggle_pp, **b2_no_w)
pp_btn.grid(row=0, column=3, padx=2)
b_btn = tk.Button(row2, text="FX: ON", bg="#252a37", fg="#ffffff", command=toggle_byp, **b2_cfg)
b_btn.grid(row=0, column=4, padx=2)

row3 = tk.Frame(right_panel, bg="#1a1d26")
row3.pack(pady=(8, 4))
b3_cfg = {"font": ("Arial", 9, "bold"), "pady": 6, "bd": 0, "cursor": "hand2"}
tk.Button(row3, text="💾 Export", width=10, bg="#38b000", fg="#ffffff", command=export_mix, **b3_cfg).pack(side="left", padx=2)
tk.Button(row3, text="📦 Save .kg", width=10, bg="#00bbf9", fg="#0b0d12", command=save_kg_project, **b3_cfg).pack(side="left", padx=2)
tk.Button(row3, text="📂 Load .kg", width=10, bg="#c77dff", fg="#0b0d12", command=load_kg_project, **b3_cfg).pack(side="left", padx=2)
scr_btn = tk.Button(row3, text="Scroll: ON", width=10, bg="#00f5d4", fg="#0b0d12", command=toggle_scroll, **b3_cfg)
scr_btn.pack(side="left", padx=2)

PRESETS = {
    "🎙️ Dry Studio": {"delay_sec": 0.12, "feedback": 0.15, "mix": 0.10, "reverb_size": 0.30, "reverb_mix": 0.15, "ping_pong": False},
    "🎶 Ballad":     {"delay_sec": 0.38, "feedback": 0.42, "mix": 0.28, "reverb_size": 0.72, "reverb_mix": 0.35, "ping_pong": False},
    "🏟️ Live Hall":  {"delay_sec": 0.45, "feedback": 0.50, "mix": 0.35, "reverb_size": 0.88, "reverb_mix": 0.48, "ping_pong": False},
    "🏓 Ping-Pong":  {"delay_sec": 0.35, "feedback": 0.55, "mix": 0.40, "reverb_size": 0.60, "reverb_mix": 0.25, "ping_pong": True},
}


def apply_preset(name):
    p = PRESETS[name]
    eng.params.update(p)
    s_delay.set(p["delay_sec"])
    s_fb.set(p["feedback"])
    s_mix.set(p["mix"])
    s_rvsize.set(p["reverb_size"])
    s_rvmix.set(p["reverb_mix"])
    pp_btn.config(
        text=f"PingPong: {'ON' if p['ping_pong'] else 'OFF'}",
        bg="#00bbf9" if p["ping_pong"] else "#252a37",
        fg="#0b0d12" if p["ping_pong"] else "#ffffff"
    )
    status_lbl.config(text=f"✨ Preset loaded: {name}", fg="#c77dff")


row4 = tk.Frame(right_panel, bg="#1a1d26")
row4.pack(pady=(8, 4))
p_cfg = {"font": ("Arial", 8, "bold"), "width": 11, "pady": 5, "bg": "#252a37", "fg": "#c77dff", "bd": 0, "cursor": "hand2"}
for col, pname in enumerate(PRESETS):
    tk.Button(row4, text=pname, command=lambda n=pname: apply_preset(n), **p_cfg).grid(row=0, column=col, padx=2)

# Set Dry Studio as the default startup sound effect
apply_preset("🎙️ Dry Studio")


# --- Compact 10-Band Vocal EQ (±12 dB with Sleek Orange Fader Bubbles) ---
eq_frame = tk.Frame(right_panel, bg="#12141a", pady=4)
eq_frame.pack(fill="x", padx=14, pady=(6, 2))

eq_faders = []
eq_val_lbls = []
TRACK_H = 54

for idx, freq in enumerate(eq.BANDS):
    col = tk.Frame(eq_frame, bg="#12141a")
    col.pack(side="left", expand=True)

    val_lbl = tk.Label(col, text="0.0", font=("Consolas", 7, "bold"), fg="#ffd166", bg="#12141a", width=4)
    val_lbl.pack()
    eq_val_lbls.append(val_lbl)

    cv = tk.Canvas(col, width=26, height=TRACK_H, bg="#12141a", highlightthickness=0, cursor="hand2")
    cv.pack()

    def draw_fader(c, db_val):
        c.delete("all")
        cy = TRACK_H // 2
        c.create_line(13, 6, 13, TRACK_H - 6, fill="#252a37", width=3, capstyle="round")
        c.create_line(7, cy, 19, cy, fill="#3b4254", width=1)
        y = cy - (db_val / 12.0) * (cy - 6)
        c.create_oval(7, y - 5, 19, y + 5, fill="#ff9f1c", outline="#ffd166", width=1)

    def make_handlers(c, i, vl):
        def apply_db(db):
            db = max(-12.0, min(12.0, round(db * 2.0) / 2.0))
            eq.update_band(i, db, eng.SAMPLE_RATE)
            vl.config(
                text=f"{db:+.1f}" if abs(db) >= 0.1 else "0.0",
                fg="#00f5d4" if db > 0 else ("#f15bb5" if db < 0 else "#ffd166")
            )
            draw_fader(c, db)

        def on_click(e):
            cy = TRACK_H // 2
            cur_db = eq.gains_db[i]
            cur_y = cy - (cur_db / 12.0) * (cy - 6)
            if abs(e.y - cur_y) > 6:
                apply_db(cur_db + (0.5 if e.y < cur_y else -0.5))

        def on_drag(e):
            cy = TRACK_H // 2
            raw = ((cy - e.y) / (cy - 6)) * 12.0
            apply_db(raw)

        return on_click, on_drag

    click_fn, drag_fn = make_handlers(cv, idx, val_lbl)
    cv.bind("<Button-1>", click_fn)
    cv.bind("<B1-Motion>", drag_fn)


    draw_fader(cv, 0.0)
    eq_faders.append((cv, draw_fader))

    lbl = f"{freq}" if freq < 1000 else f"{int(freq/1000)}k"
    tk.Label(col, text=lbl, font=("Consolas", 7, "bold"), fg="#a0aab8", bg="#12141a").pack()



def reset_all_eq():
    eq.reset_flat()
    for c, fn in eq_faders:
        fn(c, 0.0)
    for vl in eq_val_lbls:
        vl.config(text="0.0", fg="#ffd166")

tk.Button(
    eq_frame, text="FLAT", font=("Arial", 8, "bold"), width=5, pady=18,
    bg="#252a37", fg="#00f5d4", bd=0, command=reset_all_eq
).pack(side="right", padx=(4, 2))




def draw():
    global clip_until

    if mt.mode == "REC" and not mt.mic_monitor and getattr(mt, "rec_chunks", None):
        wave_data = mt.rec_chunks[-1]
    else:
        wave_data = eng.scope_out

    pk_l, pk_r = 0.0, 0.0
    if len(wave_data) > 0:
        if wave_data.ndim == 1 or wave_data.shape[1] == 1:
            mono = wave_data.flatten()
            stereo = np.column_stack((mono, mono))
        else:
            stereo = wave_data

        pk_l = float(np.max(np.abs(stereo[:, 0])))
        pk_r = float(np.max(np.abs(stereo[:, 1])))
        rta.push_audio(stereo)

    rta.draw()

    meter_cv.delete("all")
    if pk_l >= 0.98 or pk_r >= 0.98:
        clip_until = time.time() + 1.5
    is_clip = time.time() < clip_until

    for frac, txt, tcol in [
        (0.251, "-12", "#6c757d"),
        (0.501, "-6", "#00f5d4"),
        (0.750, "-2.5", "#ffd166"),
        (0.955, "-0.4", "#ff4d6d"),
        (1.000, "0dB", "#ff0055"),
    ]:
        tx = 20 + int(frac * 395)
        meter_cv.create_line(tx, 2, tx, 20, fill="#2b3040", width=1)
        meter_cv.create_text(tx, 25, text=txt, fill=tcol, font=("Consolas", 6, "bold"))

    for ch_idx, (lbl, pk) in enumerate([("L", pk_l), ("R", pk_r)]):
        y0 = 3 + ch_idx * 9
        meter_cv.create_text(9, y0 + 3, text=lbl, fill="#a0aab8", font=("Consolas", 7, "bold"))
        bar_w = int(min(1.0, pk) * 395)
        col = "#ff0055" if pk >= 0.95 else ("#ffd166" if pk >= 0.75 else "#00f5d4")
        if bar_w > 0:
            meter_cv.create_rectangle(20, y0, 20 + bar_w, y0 + 6, fill=col, outline="")

    db_val = 20 * np.log10(max(1e-5, max(pk_l, pk_r)))
    meter_cv.create_text(
        442, 14,
        text="CLIP!" if is_clip else f"{db_val:+.1f}dB",
        fill="#ff0055" if is_clip else "#00f5d4",
        font=("Consolas", 8, "bold")
    )

    cur = 0
    total = 0
    

    if mt.mode == "REC":
        global rec_max_idx, music_ended_at
        cur = int(seek_bar.get()) if is_seeking else mt.play_idx
        if not is_seeking and mt.play_idx > rec_max_idx:
            rec_max_idx = mt.play_idx

        # Auto-expand buffer in 60s chunks if acapella recording runs past 1 minute
        if len(mt.music_data) == 0 and mt.play_idx + (eng.SAMPLE_RATE * 5) >= len(mt.vocal_take):
            mt.prepare_vocal_buffer(len(mt.vocal_take) + eng.SAMPLE_RATE * 60)

        total = len(mt.music_data) if len(mt.music_data) > 0 else max(rec_max_idx, cur)
        
        if total > 0:
            seek_bar.config(to=total)
            if not is_seeking:
                seek_bar.set(cur)
            time_lbl.config(text=f"{fmt_time(cur)}/{fmt_time(total)}")

        # Live punch-in status readout
        status_lbl.config(text=f"● REC {fmt_time(cur)} (from {fmt_time(rec_start_idx)})", fg="#ff4d6d")

        # Auto-stop 1.0 second after backing music finishes
        if len(mt.music_data) > 0 and mt.play_idx >= len(mt.music_data):
            if music_ended_at == 0.0:
                music_ended_at = time.time()
            elif time.time() - music_ended_at >= 1.0:
                music_ended_at = 0.0
                stop_action()
        else:
            music_ended_at = 0.0

   
    else:
        total = max(len(mt.music_data), len(mt.vocal_take))
        if total > 0:
            cur = int(seek_bar.get()) if is_seeking else mt.play_idx
            if not is_seeking:
                seek_bar.set(cur)
            time_lbl.config(text=f"{fmt_time(cur)}/{fmt_time(total)}")

    if auto_scroll and mt.mode in ("REC", "PLAY") and not mt.is_paused and total > 0:
        intro = 40 * eng.SAMPLE_RATE
        pos = max(0.0, min(1.0, (cur - intro) / max(1, total - intro)))
        lyric_display.yview_moveto(pos)

    root.after(33, draw)



stream = sd.Stream(
    samplerate=eng.SAMPLE_RATE,
    blocksize=eng.BLOCK_SIZE,
    channels=(1, 2),
    dtype="float32",
    latency="high" if sys.platform == "win32" else None,
    callback=mt.callback
)
stream.start()
draw()
root.mainloop()
stream.stop()
stream.close()

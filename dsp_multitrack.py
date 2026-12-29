import numpy as np
import soundfile as sf
import dsp_engine as eng
import dsp_eq as eq

music_data = np.zeros((0, 2), dtype=np.float32)
vocal_take = np.zeros((0, 2), dtype=np.float32)
rec_chunks = []

mode = "IDLE"  # IDLE, REC, PLAY
is_paused = False

play_idx = 0
seek_target = None
fade_in_rem = 0
vocal_gain = 1.30
music_gain = 0.75
sync_ms = -80
mic_monitor = False


def prepare_vocal_buffer(min_len):
    global vocal_take
    target_len = max(len(music_data), len(vocal_take), min_len)
    if target_len == 0:
        target_len = eng.SAMPLE_RATE * 300
    if len(vocal_take) < target_len:
        pad = np.zeros((target_len - len(vocal_take), 2), dtype=np.float32)
        vocal_take = np.vstack((vocal_take, pad)) if len(vocal_take) > 0 else pad


def load_audio(path):
    global music_data, play_idx, seek_target, fade_in_rem, mode
    data, fs = sf.read(path, dtype="float32", always_2d=True)

    if data.shape[1] == 1:
        data = np.column_stack([data[:, 0], data[:, 0]])

    if fs != eng.SAMPLE_RATE:
        x_old = np.linspace(0, 1, len(data))
        x_new = np.linspace(0, 1, int(len(data) * eng.SAMPLE_RATE / fs))
        data = np.column_stack([np.interp(x_new, x_old, data[:, ch]) for ch in range(2)]).astype(np.float32)

    music_data = data
    play_idx = 0
    seek_target = None
    fade_in_rem = 0
    mode = "IDLE"
    eng.reset_buffers()
    return len(music_data)


def get_aligned_vocal(start_idx, frames):
    if len(vocal_take) == 0:
        return np.zeros((frames, 2), dtype=np.float32)
    shift = int((sync_ms / 1000.0) * eng.SAMPLE_RATE)
    v_start = start_idx - shift
    out = np.zeros((frames, 2), dtype=np.float32)
    for i in range(frames):
        idx = v_start + i
        if 0 <= idx < len(vocal_take):
            out[i] = vocal_take[idx]
    return out


def callback(indata, outdata, frames, time, status):
    global play_idx, mode, seek_target, fade_in_rem, vocal_take

    if seek_target is not None:
        if mode == "REC" and seek_target < play_idx and len(vocal_take) > seek_target:
            vocal_take[seek_target:play_idx] = 0.0
        play_idx = seek_target
        seek_target = None
        fade_in_rem = 480  # 10ms anti-click ramp at 48kHz
        eng.reset_buffers()

    dry_in = indata.copy()
    if dry_in.ndim == 1 or dry_in.shape[1] == 1:
        mono = dry_in.flatten()
        dry_in = np.column_stack((mono, mono))

    m_blk = np.zeros((frames, 2), dtype=np.float32)
    if mode in ("REC", "PLAY") and len(music_data) > 0:
        end = play_idx + frames
        if end <= len(music_data):
            m_blk[:] = music_data[play_idx:end]
        else:
            rem = max(0, len(music_data) - play_idx)
            if rem > 0:
                m_blk[:rem] = music_data[play_idx:]

    if mode == "REC":
        rec_chunks.append(dry_in)
        if len(rec_chunks) > 4:
            rec_chunks.pop(0)
        end = play_idx + frames
        if end <= len(vocal_take):
            vocal_take[play_idx:end] = dry_in
        v_eq = eq.process_eq(dry_in * vocal_gain) if mic_monitor else np.zeros((frames, 2), dtype=np.float32)
        mon = eng.process_block(v_eq) if mic_monitor else np.zeros((frames, 2), dtype=np.float32)
        master = np.tanh(mon + m_blk * music_gain)
        play_idx += frames

    elif mode == "PLAY":
        if is_paused:
            master = np.zeros((frames, 2), dtype=np.float32)
        else:
            v_eq = eq.process_eq(get_aligned_vocal(play_idx, frames) * vocal_gain)
            v_wet = eng.process_block(v_eq)
            master = np.tanh(v_wet + m_blk * music_gain)
            play_idx += frames
            if play_idx >= max(len(music_data), len(vocal_take)):
                play_idx = 0
                mode = "IDLE"
                eng.reset_buffers()
    else:
        master = np.zeros((frames, 2), dtype=np.float32)

    if fade_in_rem > 0:
        n = min(frames, fade_in_rem)
        ramp = np.linspace(1.0 - (fade_in_rem / 480.0), 1.0 - ((fade_in_rem - n) / 480.0), n, dtype=np.float32)[:, None]
        master[:n] *= ramp
        fade_in_rem -= n

    eng.scope_out = master
    outdata[:] = master


def render_export(path):
    tail_samples = eng.SAMPLE_RATE * 2
    total_len = max(len(music_data), len(vocal_take)) + tail_samples
    eng.reset_buffers()
    blocks = []
    for pos in range(0, total_len, eng.BLOCK_SIZE):
        v_eq = eq.process_eq(get_aligned_vocal(pos, eng.BLOCK_SIZE) * vocal_gain)
        v_wet = eng.process_block(v_eq)
        m_blk = np.zeros((eng.BLOCK_SIZE, 2), dtype=np.float32)
        if pos < len(music_data):
            sl = music_data[pos:pos + eng.BLOCK_SIZE]
            m_blk[:len(sl)] = sl
        blocks.append(np.tanh(v_wet + m_blk * music_gain))

    subtype = "PCM_24" if path.lower().endswith((".wav", ".flac")) else None
    sf.write(path, np.vstack(blocks)[:total_len], eng.SAMPLE_RATE, subtype=subtype)

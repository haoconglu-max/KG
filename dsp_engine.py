# --- DSP Engine Stereo (Reverb + Ping-Pong Delay) --- #

import numpy as np

SAMPLE_RATE = 48000
BLOCK_SIZE = 1024
MAX_DELAY_SEC = 1.5

params = {
    "reverb_size": 0.65,   # Room decay (0.00 to 0.95)
    "reverb_mix": 0.25,    # Reverb Wet/Dry (0.00 to 1.00)
    "delay_sec": 0.35,
    "feedback": 0.45,
    "mix": 0.35,
    "bit_depth": 16,
    "dither_on": False,
    "ping_pong": False,        # <--- Changed to False (OFF by default)
    "bypass": False,
}

# --- Echo / Delay State ---
max_delay_samples = int(SAMPLE_RATE * MAX_DELAY_SEC)
delay_buffer = np.zeros((max_delay_samples, 2), dtype=np.float32)
write_idx = 0

# --- Stereo Reverb State (4 Parallel Combs + 2 Series All-Pass Diffusers) ---
# Prime-ish sample lengths tuned for 48 kHz with +23 sample stereo spread on Right channel
_COMB_LENGTHS = [
    (1687, 1687 + 23),
    (1801, 1801 + 23),
    (1949, 1949 + 23),
    (2083, 2083 + 23),
]
_AP_LENGTHS = [
    (1123, 1123 + 23),
    (1327, 1327 + 23),
]

_comb_bufs = [[np.zeros(l, dtype=np.float32), np.zeros(r, dtype=np.float32)] for l, r in _COMB_LENGTHS]
_comb_idx = [[0, 0] for _ in _COMB_LENGTHS]
_comb_lp = [[0.0, 0.0] for _ in _COMB_LENGTHS]

_ap_bufs = [[np.zeros(l, dtype=np.float32), np.zeros(r, dtype=np.float32)] for l, r in _AP_LENGTHS]
_ap_idx = [[0, 0] for _ in _AP_LENGTHS]

scope_in = np.zeros((BLOCK_SIZE, 2), dtype=np.float32)
scope_out = np.zeros((BLOCK_SIZE, 2), dtype=np.float32)
peak_in = 0.0
peak_out = 0.0


def reset_buffers():
    """Clears both echo and reverb tails cleanly on seek or stop."""
    global write_idx
    delay_buffer.fill(0)
    write_idx = 0
    for c in range(len(_COMB_LENGTHS)):
        for ch in range(2):
            _comb_bufs[c][ch].fill(0)
            _comb_idx[c][ch] = 0
            _comb_lp[c][ch] = 0.0
    for a in range(len(_AP_LENGTHS)):
        for ch in range(2):
            _ap_bufs[a][ch].fill(0)
            _ap_idx[a][ch] = 0


def apply_dither(signal, bit_depth, dither_on):
    if bit_depth >= 16 and not dither_on:
        return signal
    levels = 2 ** (bit_depth - 1)
    if dither_on:
        noise = (np.random.random(signal.shape) - np.random.random(signal.shape)) / levels
        signal = signal + noise.astype(np.float32)
    if bit_depth < 16:
        signal = np.round(signal * levels) / levels
    return np.clip(signal, -1.0, 1.0)



def _process_reverb(dry):
    rv_mix = params["reverb_mix"]
    if rv_mix <= 0.001:
        return dry

    frames = len(dry)
    fb = 0.50 + params["reverb_size"] * 0.44
    damp = 0.25
    wet = np.zeros_like(dry)
    offsets = np.arange(frames)

    # 1. Parallel Damped Comb Filters
    for c in range(len(_COMB_LENGTHS)):
        for ch in range(2):
            buf = _comb_bufs[c][ch]
            blen = len(buf)
            idx = _comb_idx[c][ch]
            lp = _comb_lp[c][ch]
            inp = dry[:, ch]

            pos = (idx + offsets) % blen
            delayed = buf[pos].copy()
            wet[:, ch] += delayed

            new_vals = np.empty(frames, dtype=np.float32)
            for i in range(frames):
                lp = delayed[i] * (1.0 - damp) + lp * damp
                new_vals[i] = inp[i] + lp * fb
            _comb_lp[c][ch] = lp

            buf[pos] = new_vals
            _comb_idx[c][ch] = (idx + frames) % blen

    wet *= 0.25

    # 2. Series All-Pass Diffusers (safe for buffers shorter than BLOCK_SIZE)
    ap_g = 0.5
    for a in range(len(_AP_LENGTHS)):
        for ch in range(2):
            buf = _ap_bufs[a][ch]
            blen = len(buf)
            idx = _ap_idx[a][ch]
            inp = wet[:, ch]

            pos = (idx + offsets) % blen
            delayed = buf[pos].copy()

            new_buf = inp + delayed * ap_g
            wet[:, ch] = delayed - ap_g * new_buf

            buf[pos] = new_buf
            _ap_idx[a][ch] = (idx + frames) % blen

    return (1.0 - rv_mix) * dry + rv_mix * wet




def process_block(dry):
    """Core stereo DSP block processor (Reverb -> Stereo/Ping-Pong Echo)."""
    global write_idx, scope_in, scope_out, peak_in, peak_out

    if dry.ndim == 1:
        dry = np.column_stack((dry, dry))

    frames = len(dry)
    if params["bypass"]:
        processed = dry.copy()
    else:
        # Stage 1: Stereo Room/Hall Reverb
        stage1 = _process_reverb(dry)

        # Stage 2: Stereo / Ping-Pong Echo
        d_samp = max(1, int(SAMPLE_RATE * params["delay_sec"]))
        r_idx = (write_idx - d_samp) % max_delay_samples
        end_r = r_idx + frames

        if end_r <= max_delay_samples:
            wet = delay_buffer[r_idx:end_r].copy()
        else:
            first = max_delay_samples - r_idx
            wet = np.vstack((delay_buffer[r_idx:], delay_buffer[:frames - first]))




        # fb_signal = wet[:, ::-1] if params["ping_pong"] else wet
        # echo = stage1 + fb_signal * params["feedback"]


        fb_signal = wet[:, ::-1] if params["ping_pong"] else wet
        if params["ping_pong"]:
            # Feed mono-summed input into Left channel only so bounces alternate L -> R -> L -> R
            in_feed = np.zeros_like(stage1)
            in_feed[:, 0] = 0.5 * (stage1[:, 0] + stage1[:, 1])
            echo = in_feed + fb_signal * params["feedback"]
        else:
            echo = stage1 + fb_signal * params["feedback"]



        end_w = write_idx + frames
        if end_w <= max_delay_samples:
            delay_buffer[write_idx:end_w] = echo
        else:
            first = max_delay_samples - write_idx
            delay_buffer[write_idx:] = echo[:first]
            delay_buffer[:frames - first] = echo[first:]

        write_idx = end_w % max_delay_samples
        processed = (1.0 - params["mix"]) * stage1 + params["mix"] * wet
        processed = apply_dither(processed, params["bit_depth"], params["dither_on"])

    scope_in, scope_out = dry, processed
    peak_in = float(np.max(np.abs(dry)))
    peak_out = float(np.max(np.abs(processed)))
    return processed


def audio_callback(indata, outdata, frames, time, status):
    outdata[:] = process_block(indata.copy())

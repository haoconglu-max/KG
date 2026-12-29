import numpy as np
from scipy.signal import lfilter

# Standard ISO 10-Band Octave Frequencies (Hz)
BANDS = [31, 62, 125, 250, 500, 1000, 2000, 4000, 8000, 16000]
gains_db = [0.0] * 10
master_vol = 0.85
eq_enabled = True

_coeffs = [None] * 10
_states = [np.zeros((2, 2), dtype=np.float32) for _ in range(10)]


def update_band(idx, db_val, fs=48000):
    gains_db[idx] = float(db_val)
    if abs(gains_db[idx]) < 0.05:
        _coeffs[idx] = None
        return
    A = 10 ** (gains_db[idx] / 40.0)
    w0 = 2.0 * np.pi * BANDS[idx] / fs
    alpha = np.sin(w0) / (2.0 * 1.4)  # Q = 1.4 for 1-octave ISO spacing
    cos_w = np.cos(w0)

    b0 = 1.0 + alpha * A
    b1 = -2.0 * cos_w
    b2 = 1.0 - alpha * A
    a0 = 1.0 + alpha / A
    a1 = -2.0 * cos_w
    a2 = 1.0 - alpha / A

    _coeffs[idx] = (
        np.array([b0 / a0, b1 / a0, b2 / a0], dtype=np.float32),
        np.array([1.0, a1 / a0, a2 / a0], dtype=np.float32),
    )


def reset_flat():
    for i in range(10):
        update_band(i, 0.0)
        _states[i].fill(0.0)


def process_eq(stereo_block):
    out = stereo_block
    if eq_enabled:
        for i in range(10):
            if _coeffs[i] is not None:
                b, a = _coeffs[i]
                out, _states[i] = lfilter(b, a, out, axis=0, zi=_states[i])
    # Apply Master Pre-Amp Volume with smooth soft-clip safety
    out = np.tanh(out * master_vol)
    return out.astype(np.float32)

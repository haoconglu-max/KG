import numpy as np
import dsp_eq as eq
import dsp_engine as eng

class SpectrumAnalyzer:
    def __init__(self, canvas, width=780, height=140, fft_size=2048):
        self.cv = canvas
        self.w = width
        self.h = height
        self.fft_size = fft_size
        self.ring = np.zeros((fft_size, 2), dtype=np.float32)
        self.window = np.hanning(fft_size).astype(np.float32)
        
        num_bands = len(eq.BANDS)
        self.smooth_l = np.zeros(num_bands, dtype=np.float32)
        self.smooth_r = np.zeros(num_bands, dtype=np.float32)
        self.peak_l = np.zeros(num_bands, dtype=np.float32)
        self.peak_r = np.zeros(num_bands, dtype=np.float32)
        
        self._build_band_bins()

    def _build_band_bins(self):
        freqs = np.fft.rfftfreq(self.fft_size, 1.0 / eng.SAMPLE_RATE)
        bands = eq.BANDS
        self.band_slices = []
        for i, fc in enumerate(bands):
            low = fc / np.sqrt(2) if i > 0 else 20.0
            high = fc * np.sqrt(2) if i < len(bands) - 1 else eng.SAMPLE_RATE / 2.0
            idx = np.where((freqs >= low) & (freqs < high))[0]
            if len(idx) == 0:
                idx = np.array([np.argmin(np.abs(freqs - fc))])
            self.band_slices.append(idx)

    def push_audio(self, block):
        """Ultra-fast lock-free ring update for the real-time audio callback."""
        n = len(block)
        if n == 0:
            return
        if n >= self.fft_size:
            self.ring[:] = block[-self.fft_size:]
        else:
            self.ring[:-n] = self.ring[n:]
            self.ring[-n:] = block

    def _compute_levels(self):
        # Compute L and R magnitudes in dB mapped to 0.0 - 1.0 (from -60 dB to 0 dB)
        spec_l = np.abs(np.fft.rfft(self.ring[:, 0] * self.window)) / (self.fft_size * 0.25)
        spec_r = np.abs(np.fft.rfft(self.ring[:, 1] * self.window)) / (self.fft_size * 0.25)
        
        raw_l = np.zeros(len(self.band_slices), dtype=np.float32)
        raw_r = np.zeros(len(self.band_slices), dtype=np.float32)
        
        for i, idx in enumerate(self.band_slices):
            # Subtle +1.5dB/oct tilt compensation so highs look balanced like pro RTA meters
            tilt = 1.0 + (i * 0.18)
            mag_l = np.max(spec_l[idx]) * tilt
            mag_r = np.max(spec_r[idx]) * tilt
            db_l = 20.0 * np.log10(max(1e-5, mag_l))
            db_r = 20.0 * np.log10(max(1e-5, mag_r))
            raw_l[i] = np.clip((db_l + 60.0) / 60.0, 0.0, 1.0)
            raw_r[i] = np.clip((db_r + 60.0) / 60.0, 0.0, 1.0)

        # Fast attack, smooth ballistic decay
        self.smooth_l = np.maximum(raw_l, self.smooth_l * 0.82)
        self.smooth_r = np.maximum(raw_r, self.smooth_r * 0.82)
        self.peak_l = np.maximum(self.smooth_l, self.peak_l - 0.012)
        self.peak_r = np.maximum(self.smooth_r, self.peak_r - 0.012)

    def draw(self):
        self._compute_levels()
        self.cv.delete("all")
        
        num_bands = len(eq.BANDS)
        pad_x = 36
        usable_w = self.w - pad_x - 14
        col_w = usable_w / num_bands
        bar_w = max(8, int((col_w - 14) / 2))
        top_y, bot_y = 10, self.h - 20
        max_h = bot_y - top_y

        # Horizontal dB grid lines (-48, -36, -24, -12, -6, 0 dB)
        for db in [-48, -36, -24, -12, -6, 0]:
            frac = (db + 60.0) / 60.0
            y = bot_y - frac * max_h
            self.cv.create_line(pad_x - 4, y, self.w - 10, y, fill="#1b202c", width=1)
            self.cv.create_text(18, y, text=f"{db}", fill="#5c677d", font=("Consolas", 7, "bold"))

        # Draw 10 stereo vertical bars + floating peak caps
        for i, freq in enumerate(eq.BANDS):
            cx = pad_x + i * col_w + col_w / 2
            x_l1 = cx - bar_w - 1
            x_l2 = cx - 1
            x_r1 = cx + 1
            x_r2 = cx + bar_w + 1

            for val, pk, x1, x2 in [
                (self.smooth_l[i], self.peak_l[i], x_l1, x_l2),
                (self.smooth_r[i], self.peak_r[i], x_r1, x_r2)
            ]:
                h_px = val * max_h
                if h_px > 1:
                    # Segmented LED look
                    y_curr = bot_y
                    step_px = 4
                    while y_curr > bot_y - h_px:
                        seg_top = max(bot_y - h_px, y_curr - step_px + 1)
                        ratio = (bot_y - seg_top) / max_h
                        col = "#ff0055" if ratio > 0.88 else ("#ffd166" if ratio > 0.72 else "#00f5d4")
                        self.cv.create_rectangle(x1, seg_top, x2, y_curr, fill=col, outline="")
                        y_curr -= step_px

                # Peak hold cap
                if pk > 0.02:
                    py = bot_y - pk * max_h
                    self.cv.create_line(x1, py, x2, py, fill="#ffffff", width=1.5)

            lbl = f"{freq}Hz" if freq < 1000 else f"{freq/1000:.1f}k"
            self.cv.create_text(cx, self.h - 9, text=lbl, fill="#a0aab8", font=("Consolas", 8, "bold"))

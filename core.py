# -*- coding: utf-8 -*-
"""Separation / YouTube / clip-saving logic for the native app (native_app.py).

No UI, no web server. Everything runs in the calling thread; long steps report
progress through a Job and stop at the next checkpoint when job.cancel() is called.
Models stay loaded between runs (one separation model + the de-echo model), so the
second song starts at once.
"""
import datetime
import gc
import os
import re
import shutil
import subprocess
import sys
import threading
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ENGINE = os.path.join(HERE, "engine")
MODELS = os.path.join(HERE, "models")
BIN = os.path.join(HERE, "bin")
FFMPEG = os.path.join(BIN, "ffmpeg.exe") if os.path.exists(os.path.join(BIN, "ffmpeg.exe")) else "ffmpeg"
WORK_ROOT = os.path.join(HERE, "work")
OUT_ROOT = os.path.join(HERE, "output")
DL_DIR = os.path.join(HERE, "downloads")
NOWIN = 0x08000000 if os.name == "nt" else 0  # CREATE_NO_WINDOW

# bin\ = ffmpeg; venv\Scripts\ = deno.exe (JavaScript runtime yt-dlp needs for YouTube)
os.environ["PATH"] = os.pathsep.join([BIN, os.path.join(HERE, "venv", "Scripts"), os.environ.get("PATH", "")])
if ENGINE not in sys.path:
    sys.path.insert(0, ENGINE)

import numpy as np  # noqa: E402
import soundfile as sf  # noqa: E402
import soxr  # noqa: E402
import torch  # noqa: E402

from i18n import t  # noqa: E402

MODES = ["ins", "voc", "both"]
SEP_MODELS = {
    "roformer": "model_bs_roformer_ep_317_sdr_12.9755.ckpt",
    "hp2": "HP2_all_vocals.pth",
    "hp5": "HP5_only_main_vocal.pth",
}
ECHO_MODELS = {"none": None, "deecho": "VR-DeEchoDeReverb.pth"}
DENOISE = {"none": None, "light": "afftdn=nf=-30", "medium": "afftdn=nf=-25:nr=15", "strong": "afftdn=nf=-20:nr=25"}

LOCK = threading.Lock()


class UserError(Exception):
    """A problem to show the user as is (already translated)."""


class Cancelled(Exception):
    pass


class Job:
    """Progress + cancel channel between a worker and the UI."""

    def __init__(self, on_progress=None):
        self._cancel = threading.Event()
        self.on_progress = on_progress or (lambda f, text: None)
        self.span = (0.0, 1.0)
        self.text = ""

    def cancel(self):
        self._cancel.set()

    @property
    def cancelled(self):
        return self._cancel.is_set()

    def check(self):
        if self._cancel.is_set():
            raise Cancelled()

    def progress(self, f, text=None):
        """f in 0..1 of the current span."""
        self.check()
        if text is not None:
            self.text = text
        lo, hi = self.span
        self.on_progress(lo + (hi - lo) * max(0.0, min(1.0, float(f))), self.text)


def log(*a):
    print(time.strftime("[%H:%M:%S]"), *a, flush=True)


# ---------------------------------------------------------------- engine progress hook
_ACTIVE = {"job": None, "lo": 0.0, "hi": 1.0}


class _ProgressBar:
    """Stands in for tqdm inside the engine: reports progress and stops on cancel."""

    def __init__(self, iterable=None, total=None, **_k):
        self.iterable = iterable
        if total is None and iterable is not None:
            try:
                total = len(iterable)
            except TypeError:
                total = None
        self.total, self.n = total or 0, 0

    def _tick(self, k=1):
        self.n += k
        job = _ACTIVE["job"]
        if job is not None:
            job.check()
            if self.total:
                lo, hi = _ACTIVE["lo"], _ACTIVE["hi"]
                job.progress(lo + (hi - lo) * min(1.0, self.n / self.total))

    def update(self, k=1):
        self._tick(k)

    def __iter__(self):
        for x in self.iterable:
            yield x
            self._tick()

    def close(self):
        pass

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def set_description(self, *a, **k):
        pass


def _hook_engine():
    import bsroformer  # noqa: F401
    import vr  # noqa: F401

    for name, mod in list(sys.modules.items()):
        f = getattr(mod, "__file__", None) or ""
        if f.startswith(ENGINE) and hasattr(mod, "tqdm"):
            mod.tqdm = _ProgressBar


# ---------------------------------------------------------------- utilities
def ensure_dirs():
    for d in (WORK_ROOT, OUT_ROOT, DL_DIR):
        os.makedirs(d, exist_ok=True)


def cleanup_old_work(keep_hours=24):
    if not os.path.isdir(WORK_ROOT):
        return
    now = time.time()
    for d in os.listdir(WORK_ROOT):
        p = os.path.join(WORK_ROOT, d)
        try:
            if os.path.isdir(p) and now - os.path.getmtime(p) > keep_hours * 3600:
                shutil.rmtree(p, ignore_errors=True)
        except Exception:
            pass


def run_ffmpeg(args):
    cmd = [FFMPEG, "-hide_banner", "-loglevel", "error", "-y"] + args
    p = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", creationflags=NOWIN)
    if p.returncode != 0:
        raise UserError(t("msg.ffmpeg_failed", err=(p.stderr or "")[-800:]))


def pick_device(need_mb=3000):
    if torch.cuda.is_available():
        try:
            free, _total = torch.cuda.mem_get_info()
            if free / 2**20 >= need_mb:
                return "cuda", True, t("dev.gpu", name=torch.cuda.get_device_name(0), free=free / 2**30)
            return "cpu", False, t("dev.gpu_low", free=free / 2**30)
        except Exception:
            pass
    return "cpu", False, t("dev.cpu")


def fmt_t(sec):
    m, s = divmod(max(0.0, sec), 60)
    return f"{int(m)}:{s:05.2f}"


def safe_name(s, default="clip"):
    s = re.sub(r'[\\/:*?"<>|\s]+', "_", (s or "").strip()).strip("._")
    return s[:80] or default


def resample(x, sr_from, sr_to):
    """x: (ch, n) float32"""
    if sr_from == sr_to:
        return x
    return soxr.resample(x.T, sr_from, sr_to, quality="VHQ").T.astype(np.float32)


def fit_len(x, n):
    if x.shape[1] >= n:
        return x[:, :n]
    return np.pad(x, ((0, 0), (0, n - x.shape[1])))


def read_ch(path):
    x, sr = sf.read(path, dtype="float32", always_2d=True)
    return x.T, sr


def write_full(path, x, sr):
    """x: (ch, n). 24-bit wav; scales down only if it would clip."""
    pk = float(np.max(np.abs(x))) if x.size else 0.0
    note = ""
    if pk > 0.999:
        x = x * (0.999 / pk)
        note = t("msg.peak_note", pk=pk, db=float(20 * np.log10(pk / 0.999)))
    sf.write(path, x.T, sr, subtype="PCM_24")
    return note


# ---------------------------------------------------------------- models (cached)
_CACHE = {}  # role -> (key, model object); role is "sep" or "echo"


def _free_gpu():
    gc.collect()
    if torch.cuda.is_available():
        torch.cuda.empty_cache()


def drop_models():
    for role in list(_CACHE):
        _, m = _CACHE.pop(role)
        try:
            del m.model
        except Exception:
            pass
    _free_gpu()


def _get_model(role, fname, device, half):
    key = (fname, device, half)
    if role in _CACHE and _CACHE[role][0] == key:
        return _CACHE[role][1]
    if role in _CACHE:
        _, old = _CACHE.pop(role)
        try:
            del old.model
        except Exception:
            pass
        _free_gpu()
    _hook_engine()
    path = os.path.join(MODELS, fname)
    log("loading model", fname, device)
    if fname.endswith(".ckpt"):
        from bsroformer import Roformer_Loader

        m = Roformer_Loader(model_path=path, config_path=path[:-5] + ".yaml", device=device, is_half=half)
        m.model.eval()
    else:
        from vr import AudioPre, AudioPreDeEcho

        cls = AudioPreDeEcho if "DeEcho" in fname else AudioPre
        m = cls(agg=10, model_path=path, device=device, is_half=half)
    _CACHE[role] = (key, m)
    return m


def _run_roformer(fname, inp44, device, half):
    m = _get_model("sep", fname, device, half)
    mix, _sr = read_ch(inp44)
    with torch.no_grad():
        res = m.demix_track(m.model, torch.tensor(mix, dtype=torch.float32), device)
    return np.asarray(res[m.config["training"]["target_instrument"] or "vocals"], dtype=np.float32)


def _run_vr(role, fname, inp_wav, out_dir, device, half):
    """Runs one VR (UVR5 .pth) model; returns {'vocals': path, 'instrumental': path}."""
    a_dir, b_dir = os.path.join(out_dir, "a"), os.path.join(out_dir, "b")
    shutil.rmtree(out_dir, ignore_errors=True)
    os.makedirs(a_dir)
    os.makedirs(b_dir)
    m = _get_model(role, fname, device, half)
    m._path_audio_(inp_wav, a_dir, b_dir, "wav", False)
    out = {}
    for d in (a_dir, b_dir):
        for f in os.listdir(d):
            if f.lower().endswith(".wav"):
                out["vocals" if f.startswith("vocal_") else "instrumental"] = os.path.join(d, f)
    if "vocals" not in out:
        raise UserError(t("msg.no_vocal_file", name=fname))
    return out


def _separate_core(orig, inp44, fname, work, device, half):
    mix, sr0 = read_ch(orig)
    n = mix.shape[1]
    if fname.endswith(".ckpt"):
        voc = fit_len(resample(_run_roformer(fname, inp44, device, half), 44100, sr0), n)
        ins = mix - voc  # residual keeps everything above 22 kHz and the exact original mix
    else:
        paths = _run_vr("sep", fname, inp44, os.path.join(work, "sep"), device, half)
        v, vsr = read_ch(paths["vocals"])
        voc = fit_len(resample(v, vsr, sr0), n)
        if "instrumental" in paths:
            i_, isr = read_ch(paths["instrumental"])
            ins = fit_len(resample(i_, isr, sr0), n)
        else:
            ins = mix - voc
    return voc, ins, sr0


# ---------------------------------------------------------------- separation
def separate(src, mode, sep_key, echo_key, denoise_key, extra_fmts, job):
    """Returns {'stems': {key: path}, 'orig': wav, 'base': name, 'out': dir, 'log': [lines]}."""
    if not src or not os.path.exists(src):
        raise UserError(t("msg.pick_file"))
    mode = mode if mode in MODES else "ins"
    sep_key = sep_key if sep_key in SEP_MODELS else "roformer"
    ensure_dirs()
    stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
    work = os.path.join(WORK_ROOT, stamp)
    os.makedirs(work, exist_ok=True)
    base = safe_name(os.path.splitext(os.path.basename(src))[0], "audio")
    out_dir = os.path.join(OUT_ROOT, base)
    os.makedirs(out_dir, exist_ok=True)
    want_voc, want_ins = mode in ("voc", "both"), mode in ("ins", "both")
    msgs = []
    with LOCK:
        t0 = time.time()
        job.progress(0.02, t("msg.p_convert"))
        orig = os.path.join(work, "original.wav")
        run_ffmpeg(["-i", src, "-vn", "-ac", "2", "-c:a", "pcm_f32le", orig])
        info = sf.info(orig)
        dur, sr0 = info.duration, info.samplerate
        inp44 = orig
        if sr0 != 44100:
            inp44 = os.path.join(work, "model_in_44k.wav")
            run_ffmpeg(["-i", orig, "-ar", "44100", "-c:a", "pcm_f32le", inp44])
        msgs.append(t("msg.file_info", name=os.path.basename(src), dur=fmt_t(dur), sr=sr0))

        device, half, dev_msg = pick_device()
        msgs.append(t("msg.device", dev=dev_msg))
        job.progress(0.08, t("msg.p_separating", model=t(f"model.{sep_key}.short"), dev=dev_msg))
        log("separate", src, mode, sep_key, dev_msg)
        fname = SEP_MODELS[sep_key]
        t1 = time.time()
        _ACTIVE.update(job=job, lo=0.1, hi=0.7)
        try:
            try:
                voc, ins, sr0 = _separate_core(orig, inp44, fname, work, device, half)
            except torch.cuda.OutOfMemoryError:
                drop_models()
                msgs.append(t("msg.oom_cpu"))
                device, half = "cpu", False
                voc, ins, sr0 = _separate_core(orig, inp44, fname, work, device, half)
            msgs.append(t("msg.sep_time", s=time.time() - t1))

            stems = {}
            if want_ins:
                job.progress(0.72, t("msg.p_write_ins"))
                p = os.path.join(out_dir, f"{base}_instrumental.wav")
                note = write_full(p, ins, sr0)
                stems["instrumental"] = p
                msgs.append(t("msg.ins_to", path=p, note=note))
            if want_voc:
                job.progress(0.76, t("msg.p_vocals"))
                raw = os.path.join(work, "vocals_raw.wav")
                echo_f = ECHO_MODELS.get(echo_key)
                # the de-echo model reads at 44.1 kHz (librosa would need resampy for other rates);
                # the ffmpeg step below writes the result back at the original rate
                if echo_f and sr0 != 44100:
                    sf.write(raw, resample(voc, sr0, 44100).T, 44100, subtype="FLOAT")
                else:
                    sf.write(raw, voc.T, sr0, subtype="FLOAT")
                cur = raw
                if echo_f:
                    job.progress(0.78, t("msg.p_deecho"))
                    _ACTIVE.update(lo=0.78, hi=0.88)
                    cur = _run_vr("echo", echo_f, cur, os.path.join(work, "echo"), device, half)["vocals"]
                p = os.path.join(out_dir, f"{base}_vocals.wav")
                filters = ["highpass=f=60"]
                if DENOISE.get(denoise_key):
                    filters.append(DENOISE[denoise_key])
                run_ffmpeg(["-i", cur, "-af", ",".join(filters), "-ar", str(sr0), "-c:a", "pcm_s24le", p])
                stems["vocals"] = p
                msgs.append(t("msg.voc_to", path=p))
        finally:
            _ACTIVE.update(job=None)
            _free_gpu()

        for fmt in extra_fmts or []:
            job.progress(0.92, t("msg.p_save_fmt", fmt=fmt))
            for key, p in stems.items():
                q = p[:-4] + "." + fmt.lower()
                if fmt == "MP3":
                    run_ffmpeg(["-i", p, "-c:a", "libmp3lame", "-b:a", "320k", q])
                else:
                    run_ffmpeg(["-i", p, "-c:a", "flac", "-sample_fmt", "s32", q])
                msgs.append(t("msg.stem_fmt_to", stem=t(f"stem.{key}"), fmt=fmt, path=q))
        for sub in ("sep", "echo"):
            shutil.rmtree(os.path.join(work, sub), ignore_errors=True)
        msgs.append(t("msg.all_done", s=time.time() - t0))
        job.progress(1.0, t("msg.all_done", s=time.time() - t0))
        log("done", stems)
    return {"stems": stems, "orig": orig, "base": base, "out": out_dir, "log": msgs}


# ---------------------------------------------------------------- clips
def _next_index(out_dir, prefix):
    pat = re.compile(re.escape(prefix) + r"_(\d+)\.wav$", re.I)
    nums = [int(m.group(1)) for f in os.listdir(out_dir) if (m := pat.match(f))]
    return max(nums, default=0) + 1


def read_cut(wav, a, b, fade_ms=10):
    """[a, b] seconds of wav at its own rate and channels, with a short fade at both ends. Returns (data, sr)."""
    a, b = sorted((float(a), float(b)))
    if b - a < 0.05:
        raise UserError(t("msg.sel_short"))
    info = sf.info(wav)
    sr = info.samplerate
    s0, s1 = max(0, int(round(a * sr))), min(info.frames, int(round(b * sr)))
    data, _ = sf.read(wav, start=s0, stop=max(s0, s1), dtype="float32", always_2d=True)
    n = int(sr * fade_ms / 1000)
    if n and data.shape[0] > 2 * n:
        ramp = np.linspace(0, 1, n, dtype=np.float32)[:, None]
        data[:n] *= ramp
        data[-n:] *= ramp[::-1]
    return np.clip(data, -1, 1), sr


def save_clip(wav, a, b, out_dir, prefix, fade_ms=10):
    """Saves [a, b] seconds of wav as 24-bit wav (original rate and channels). Returns the path."""
    data, sr = read_cut(wav, a, b, fade_ms)
    os.makedirs(out_dir, exist_ok=True)
    k = _next_index(out_dir, prefix)
    p = os.path.join(out_dir, f"{prefix}_{k:03d}.wav")
    sf.write(p, data, sr, subtype="PCM_24")
    return p


# ---------------------------------------------------------------- segment list
def auto_split(wav, thresh_db, min_silence, min_len, max_len, pad_ms, job):
    """Finds the sounding parts of wav, cut at silences.

    thresh_db: a 10 ms frame counts as silent when it is this many dB below the loudest frame (negative).
    min_silence: only a silence at least this long (s) cuts; shorter pauses stay inside a segment.
    min_len: segments shorter than this (s) are dropped. max_len: longer ones are cut again at their
    quietest point (0 = no limit). pad_ms: silence kept before/after each segment, never past the
    middle of the gap to its neighbour. Returns [(start, end), ...] in seconds.
    """
    info = sf.info(wav)
    sr, frames = info.samplerate, info.frames
    if frames <= 0:
        return []
    dur = frames / sr
    hop = max(1, int(sr * 0.01))
    hop_s = hop / sr
    energy, done = [], 0
    job.progress(0.0, t("seg.p_analyze"))
    for block in sf.blocks(wav, blocksize=hop * 2000, dtype="float32", always_2d=True):
        m = block.mean(axis=1)
        r = len(m) % hop
        if r:
            m = np.pad(m, (0, hop - r))
        energy.append((m.reshape(-1, hop) ** 2).mean(axis=1))
        done += len(block)
        job.progress(0.85 * done / frames)
    e = np.concatenate(energy)
    e = np.convolve(e, np.ones(3) / 3, mode="same")  # 30 ms smoothing
    db = 10 * np.log10(e + 1e-12)
    loud = db > float(db.max()) + float(thresh_db)
    job.progress(0.9, t("seg.p_split"))
    edges = np.flatnonzero(np.diff(np.concatenate(([0], loud.astype(np.int8), [0]))))
    runs = edges.reshape(-1, 2)
    gap_f = max(1, int(round(float(min_silence) / hop_s)))
    merged = []
    for a, b in runs:
        if merged and a - merged[-1][1] < gap_f:
            merged[-1][1] = int(b)
        else:
            merged.append([int(a), int(b)])
    min_f = int(round(float(min_len) / hop_s))
    max_f = int(round(float(max_len) / hop_s)) if max_len and max_len > 0 else 0
    pieces = []
    for a, b in merged:
        if max_f:
            lo_f = min(max(1, min_f), max(1, max_f // 2))
            while b - a > max_f:
                lo, hi = a + lo_f, min(a + max_f, b - lo_f)
                if hi <= lo:
                    hi = a + max_f
                    lo = min(lo, hi - 1)
                cut = lo + int(np.argmin(db[lo:hi]))
                pieces.append([a, cut])
                a = cut
        pieces.append([a, b])
    pieces = [p for p in pieces if p[1] - p[0] >= max(1, min_f)]
    pad = max(0.0, float(pad_ms) / 1000)
    out = []
    for i, (a, b) in enumerate(pieces):
        sa, sb = a * hop_s, min(dur, b * hop_s)
        lo = 0.0 if i == 0 else (pieces[i - 1][1] * hop_s + sa) / 2
        hi = dur if i == len(pieces) - 1 else (sb + pieces[i + 1][0] * hop_s) / 2
        out.append((round(max(lo, sa - pad), 3), round(min(hi, sb + pad), 3)))
    job.progress(1.0, t("seg.auto_done", n=len(out)))
    return out


def segment_targets(stem_keys, segs, out_dir, base):
    """File paths for every (segment, stem): <base>_001.wav or the segment's own name; with
    more than one stem the stem key is added (<name>_vocals.wav). Returns [(seg_index, key, path)]."""
    used, out = set(), []
    for i, seg in enumerate(segs):
        name = str((seg[2] if len(seg) > 2 else "") or "").strip()
        if name.lower().endswith(".wav"):
            name = name[:-4]
        name = safe_name(name, "") if name else ""
        name = name or f"{base}_{i + 1:03d}"
        stem_name, k = name, 2
        while stem_name.lower() in used:
            stem_name, k = f"{name}_{k}", k + 1
        used.add(stem_name.lower())
        for key in stem_keys:
            fn = stem_name + (f"_{key}" if len(stem_keys) > 1 else "") + ".wav"
            out.append((i, key, os.path.join(out_dir, fn)))
    return out


def save_segments(stems, segs, targets, job, fade_ms=10):
    """stems: {key: wav}; targets from segment_targets(). Writes 24-bit wavs (original rate/channels)."""
    if not targets:
        raise UserError(t("msg.list_empty_hint"))
    os.makedirs(os.path.dirname(targets[0][2]), exist_ok=True)
    saved = []
    for n, (i, key, path) in enumerate(targets):
        job.progress(n / len(targets), t("seg.p_saving", i=n + 1, n=len(targets)))
        a, b = segs[i][0], segs[i][1]
        data, sr = read_cut(stems[key], a, b, fade_ms)
        sf.write(path, data, sr, subtype="PCM_24")
        saved.append(path)
    job.progress(1.0, t("msg.saved", n=len(saved), dir=os.path.dirname(targets[0][2])))
    return saved


# ---------------------------------------------------------------- YouTube
YT_ERRORS = [  # (pattern in yt-dlp's error text, i18n key of the friendly message)
    (r"members[- ]only|join this channel|available to this channel's members", "yt.members"),
    (r"confirm your age|age[- ]restricted|inappropriate for some users", "yt.age"),
    (r"private video", "yt.private"),
    (r"not a bot|sign in to confirm", "yt.bot"),
    (r"is not available in your country|blocked it in your country|geo", "yt.geo"),
    (r"premieres in|this live event will begin|is live|live stream", "yt.live"),
    (r"video unavailable|has been removed|does not exist|account associated with this video has been terminated",
     "yt.unavailable"),
    (r"getaddrinfo|failed to resolve|name resolution|temporary failure|timed out|connection(?:error| refused| reset)"
     r"|unable to download webpage|network is unreachable|urlopen error", "yt.network"),
    (r"requested format is not available|no video formats", "yt.no_format"),
]


def friendly_yt_error(text):
    low = (text or "").lower()
    for pat, key in YT_ERRORS:
        if re.search(pat, low):
            return t(key)
    err = [ln for ln in (text or "").splitlines() if "ERROR" in ln] or (text or "").splitlines()[-3:]
    return t("yt.generic", err=" ".join(err)[-300:])


def normalize_yt_url(url):
    """Accepts youtube.com/watch, youtu.be, /shorts/, /live/, /embed/, m. and music.youtube.com links.
    Returns a clean single-video URL (playlist parameters dropped)."""
    from urllib.parse import parse_qs, urlparse

    url = (url or "").strip().strip("<>\"'")
    if not url:
        raise UserError(t("yt.paste_first"))
    if not re.match(r"^https?://", url, re.I):
        url = "https://" + url
    u = urlparse(url)
    host = (u.hostname or "").lower()
    for pre in ("www.", "m.", "music."):
        if host.startswith(pre):
            host = host[len(pre):]
    parts = [x for x in u.path.split("/") if x]
    vid = None
    if host == "youtu.be" and parts:
        vid = parts[0]
    elif host in ("youtube.com", "youtube-nocookie.com"):
        if parts[:1] == ["watch"]:
            vid = (parse_qs(u.query).get("v") or [None])[0]
        elif len(parts) >= 2 and parts[0] in ("shorts", "live", "embed", "v"):
            vid = parts[1]
        elif parts[:1] == ["playlist"]:
            raise UserError(t("yt.playlist"))
    else:
        raise UserError(t("yt.not_yt"))
    if not vid or not re.match(r"^[A-Za-z0-9_-]{11}$", vid):
        raise UserError(t("yt.no_vid"))
    return f"https://www.youtube.com/watch?v={vid}"


def parse_time(s):
    s = str(s or "").strip()
    if not s:
        return None
    try:
        parts = [float(x) for x in s.split(":")]
    except ValueError:
        raise UserError(t("yt.bad_time", s=s))
    secs = 0.0
    for x in parts:
        secs = secs * 60 + x
    return secs


class _YtLogger:
    def __init__(self):
        self.errors = []

    def debug(self, msg):
        pass

    def info(self, msg):
        pass

    def warning(self, msg):
        pass

    def error(self, msg):
        self.errors.append(str(msg))


def download_youtube(url, t_start, t_end, job):
    """Downloads one video's best audio as wav into downloads\\. Returns the file path."""
    import yt_dlp
    from yt_dlp.utils import download_range_func

    url = normalize_yt_url(url)
    a, b = parse_time(t_start), parse_time(t_end)
    ensure_dirs()
    tag = ""
    yl = _YtLogger()
    opts = {
        "format": "bestaudio/best", "noplaylist": True, "quiet": True, "no_warnings": True, "noprogress": True,
        "logger": yl, "ffmpeg_location": BIN, "windowsfilenames": True, "updatetime": False, "overwrites": True,
        "postprocessors": [{"key": "FFmpegExtractAudio", "preferredcodec": "wav"}],
        "match_filter": yt_dlp.utils.match_filter_func("!is_live"),
    }
    if a is not None or b is not None:
        opts["download_ranges"] = download_range_func(None, [(a or 0, b if b is not None else float("inf"))])
        opts["force_keyframes_at_cuts"] = True
        tag = f"_{int(a or 0)}s-{int(b) if b is not None else 'end'}"
    opts["outtmpl"] = os.path.join(DL_DIR, "%(title).60B [%(id)s]" + tag + ".%(ext)s")

    def hook(d):
        job.check()  # raising here makes yt-dlp stop
        if d.get("status") == "downloading":
            tot = d.get("total_bytes") or d.get("total_bytes_estimate") or 0
            f = (d.get("downloaded_bytes") or 0) / tot if tot else 0.0
            job.progress(0.9 * f, t("yt.p_download", pct=f * 100))

    opts["progress_hooks"] = [hook]
    job.progress(0.0, t("yt.p_connect"))
    log("yt-dlp", url, a, b)
    try:
        with yt_dlp.YoutubeDL(opts) as ydl:
            info = ydl.extract_info(url, download=True)
    except Cancelled:
        raise
    except Exception as e:
        if job.cancelled:
            raise Cancelled()
        txt = "\n".join(yl.errors) + "\n" + str(e)
        log("yt-dlp error", txt[-600:])
        raise UserError(friendly_yt_error(txt))
    if info is None:  # rejected by the !is_live filter
        raise UserError(t("yt.live_now"))
    path = None
    for r in info.get("requested_downloads") or []:
        path = r.get("filepath") or path
    if not path or not os.path.exists(path):
        raise UserError(t("yt.no_audio"))
    job.progress(1.0, t("yt.p_done"))
    return path


def update_downloader():
    """pip-upgrades yt-dlp (+ the JS runtime it needs) inside this venv. Returns the new version string."""
    py = os.path.join(HERE, "venv", "Scripts", "python.exe")
    p = subprocess.run([py, "-m", "pip", "install", "-U", "--disable-pip-version-check", "yt-dlp", "yt-dlp-ejs", "deno"],
                       capture_output=True, text=True, encoding="utf-8", errors="replace", creationflags=NOWIN)
    if p.returncode != 0:
        log("pip error", (p.stderr or "")[-600:])
        raise UserError(friendly_yt_error(p.stderr) if "connection" in (p.stderr or "").lower()
                        else t("yt.update_failed", err=(p.stderr or "")[-300:]))
    v = subprocess.run([py, "-m", "yt_dlp", "--version"], capture_output=True, text=True, creationflags=NOWIN)
    return v.stdout.strip()

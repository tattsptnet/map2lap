"""What happens when in a recording: notes, drum hits, beats and parts, as GodoSurf analyses its songs.

A port of GodoSurf's analysis (src/analysis, VERSION 50) without its recovered drum fills, so that an imported
song has the same data as the catalogue's. The constants were tuned there on real songs."""
import math

import numpy as np

# Raise it when measure changes: saved values of another version are measured again.
VERSION = 1
FILE = "notes.json"
RATE = 22050
WINDOW, HOP, FLUX_HOP = 1024, 512, 256
HANN = np.hanning(WINDOW).astype(np.float32)
# Upper ends of bass and middle. Above them are cymbals, consonants and the top of a lead.
BASS_HZ, MID_HZ = 250., 2000.
# A spectrum line held longer than 0.7 s is a tone, one spread over 31 neighbouring lines a drum hit.
MEDIAN = 31
# How far a rise must exceed the mean of the half second to both sides, for bass, middle and high.
PERCUSSIVE, HARMONIC = (2.95, 2.65, 3.35), (2., 1.5, 1.5)
# Of the melody's peaks only those above this share of their band count: held notes waver.
MELODY_SHARE = (.67, .68, .62)
NEIGHBOURHOOD_S = .4644
PERCUSSIVE_GAP_S, HARMONIC_GAP_S = .09, .11


def _mono(audio):
    """The open sound file as mono samples at RATE."""
    rate, parts, seconds = audio.samplerate, [], 20
    # Blocks overlap by two seconds. The resampling filter rings at their ends, so one second of each is dropped.
    for number, block in enumerate(audio.blocks((seconds+2)*rate, 2*rate, dtype="float32", always_2d=True, fill_value=0)):
        size = seconds+3
        spectrum = np.fft.rfft(block.mean(axis=1), size*rate)[:size*RATE//2+1]
        level = np.fft.irfft(spectrum, size*RATE)*(RATE/rate)
        parts.append(level[0 if number == 0 else RATE:(seconds+1)*RATE].astype(np.float32))
    return np.concatenate(parts)[:audio.frames*RATE//rate] if parts else np.zeros(0, np.float32)


def _running_median(values, reach=MEDIAN//2):
    """Median of reach rows to both sides of each row, of fewer at the ends. Pure."""
    count, size = len(values), 2*reach+1
    out = np.empty_like(values)
    for i in range(count):
        if reach <= i < count-reach:
            continue
        near = np.sort(values[max(0, i-reach):i+reach+1], axis=0)
        out[i] = near[(len(near)-1)//2]
    if count >= size:
        windows = np.lib.stride_tricks.sliding_window_view(values, size, axis=0)
        for i in range(0, len(windows), 256):
            part = np.partition(windows[i:i+256], reach, axis=-1)[..., reach]
            out[reach+i:reach+i+len(part)] = part
    return out


def _overlap_add(frames):
    """Samples of windowed frames half a window apart. Pure."""
    out = np.zeros((len(frames)+1)*HOP)
    for first in (0, 1):
        part = frames[first::2].ravel()
        out[first*HOP:first*HOP+len(part)] += part
    return out


def _split(samples):
    """The drums and the held tones of a recording, as two signals of its length. Pure."""
    frames = np.lib.stride_tricks.sliding_window_view(samples, WINDOW)[::HOP]
    spectrum = np.fft.rfft(frames*HANN, axis=1).astype(np.complex64)
    level = abs(spectrum)
    held, struck = _running_median(level)**2, _running_median(level.T).T**2
    share = held/(held+struck+1e-10)
    spectrum[:, -1] = 0
    weight = _overlap_add(np.broadcast_to(HANN**2, (len(frames), WINDOW)))
    result = []
    for part in (1-share, share):
        signal = _overlap_add(np.fft.irfft(spectrum*part, WINDOW, axis=1)*HANN)
        signal = np.divide(signal, weight, out=signal, where=weight > 1e-4)
        result.append(np.pad(signal, (0, max(0, len(samples)-len(signal))))[:len(samples)].astype(np.float32))
    return result


def _rises(samples, count):
    """How much the spectrum rises at count steps of FLUX_HOP, and its level there, for bass, middle and high. Pure."""
    padded = np.pad(samples, (WINDOW//2, WINDOW))
    frames = np.lib.stride_tricks.sliding_window_view(padded, WINDOW)[::FLUX_HOP][:count]
    ends = [0, int(BASS_HZ*WINDOW/RATE)+1, int(MID_HZ*WINDOW/RATE)+1]
    rise, level, before = np.zeros((3, count)), np.zeros((3, count)), None
    for i in range(0, count, 2048):
        size = abs(np.fft.rfft(frames[i:i+2048]*HANN, axis=1))[:, :WINDOW//2]
        previous = np.vstack((size[:1] if before is None else before, size[:-1]))
        rise[:, i:i+2048] = np.add.reduceat(np.maximum(0, size-previous), ends, axis=1).T
        level[:, i:i+2048] = np.add.reduceat(size, ends, axis=1).T
        before = size[-1:]
    return rise, level


def _mean_around(values, reach):
    """Mean over reach samples to both sides of each, over fewer at the ends. Pure."""
    total = np.r_[0., np.cumsum(values, dtype=float)]
    at = np.arange(len(values))
    lo, hi = np.maximum(at-reach, 0), np.minimum(at+reach+1, len(values))
    return (total[hi]-total[lo])/(hi-lo)


def _above_surroundings(rise, factors, dt):
    """What is left of each band's rise above factors times its neighbourhood. Pure."""
    reach = max(1, round(NEIGHBOURHOOD_S/dt))
    return np.stack([np.maximum(0, band-factor*_mean_around(band, reach)) for band, factor in zip(rise, factors)])


def _rank(values, share):
    """The value below which a share of values lies. Pure."""
    return np.sort(values)[int(share*(len(values)-1))]


def _peaks(band, dt, share=0.):
    """Seconds and strengths from 0 to 1 of a band's peaks, without the weakest share of them. Pure."""
    before, at, after = band[:-2], band[1:-1], band[2:]
    i = np.flatnonzero((at > 0) & (at > before) & (at >= after))
    if not len(i):
        return np.zeros(0), np.zeros(0)
    bend = before[i]-2*at[i]+after[i]
    offset = np.where(abs(bend) > 1e-9, .5*(before[i]-after[i])/np.where(bend == 0, 1, bend), 0)
    second, height = (i+1+np.clip(offset, -.5, .5))*dt, at[i]
    scale = _rank(height, .95)
    keep = height >= _rank(height, share)
    return second[keep], (np.clip(height/scale, 0, 1) if scale >= 1e-4 else np.zeros(len(height)))[keep]


def _onsets(left, dt, source, gap, shares=(0., 0., 0.)):
    """Onsets of all bands in order. Of two closer than gap seconds the stronger one stays. Pure."""
    found = sorted(((float(t), float(s), band) for band in range(3) for t, s in zip(*_peaks(left[band], dt, shares[band]))),
                   key=lambda o: o[0])
    kept = []
    for onset in found:
        if kept and onset[0]-kept[-1][0] < gap-1e-9:
            if onset[1] > kept[-1][1]:
                kept[-1] = onset
        else:
            kept.append(onset)
    return [dict(t=round(t, 4), strength=round(s, 4), band=band, source=source, provenance="primary") for t, s, band in kept]


def _alignment(accents, dt, period, phases=24):
    """Best offset of a beat every period seconds, and how much stronger accents are on it than on average. Pure."""
    duration = len(accents)*dt
    offsets = period*np.arange(phases)/phases
    beats = offsets[:, None]+period*np.arange(math.ceil(duration/period))
    on = beats < duration
    score = np.where(on, accents[np.minimum((beats/dt).astype(int), len(accents)-1)], 0).sum(axis=1)/on.sum(axis=1)
    best = int(np.argmax(score))
    return float(offsets[best]), max(1., float(score[best]))


def _tempo_prior(bpm):
    """How likely a tempo is before listening: most songs lie within an octave around 120 BPM. Pure."""
    return np.exp(-.5*(np.log2(bpm/120)/.9)**2)


def _refined(accents, dt, period):
    """The period within 6% of the given one whose beats fit best. Pure."""
    return max((period*factor for factor in np.linspace(.94, 1.06, 401)), key=lambda p: _alignment(accents, dt, p)[1])


def _beats(strength, dt):
    """BPM, confidence from 0 to 1 and beat times from the summed rises of all bands. Pure."""
    nothing = 0., 0., []
    first, last = max(2, int(60/200/dt)), min(int(60/60/dt), len(strength)//2)
    if len(strength) < 32 or last <= first+1 or strength.mean() <= 1e-7:
        return nothing
    soft = _mean_around(strength, max(1, round(.0929/dt)))
    lags = np.arange(first, last+1)
    score = np.array([np.dot(soft[:-lag], soft[lag:])/(len(soft)-lag) for lag in lags])*_tempo_prior(60/(lags*dt))
    best = int(np.argmax(score))
    lag = float(lags[best])
    if 0 < best < len(lags)-1:
        bend = score[best-1]-2*score[best]+score[best+1]
        if abs(bend) > 1e-7:
            lag = float(np.clip(lag+.5*(score[best-1]-score[best+1])/bend, first, last))
    # A beat counts within 25 ms: a loose drummer is still on it.
    accents = _mean_around(strength, max(0, round((.05-dt)/(2*dt))))/strength.mean()
    period = _refined(accents, dt, lag*dt)
    # A snare on 2 and 4 repeats at half the tempo just as well. The accents and the likely tempo decide.
    tempi = [_refined(accents, dt, period*f) for f in (1, .5, 2) if 60 <= 60/(period*f) <= 200]
    period = max(tempi, key=lambda p: _alignment(accents, dt, p)[1]*_tempo_prior(60/p), default=period)
    ratio = _alignment(accents, dt, period)[1]
    confidence = min(1., 2*(ratio-1)/(ratio+1))
    beats = np.arange(_alignment(accents, dt, period, 192)[0], len(strength)*dt, period) if confidence >= .35 else []
    return 60/period, confidence, [round(float(t), 4) for t in beats]


def _stretched(values, low=.05, high=.74):
    """values with their own low and high percentile at 0 and 1: a loudly mastered song has quiet parts too. Pure."""
    bottom, top = _rank(values, low), _rank(values, high)
    return np.clip((values-bottom)/(top-bottom), 0, 1) if top-bottom >= 1e-4 else np.full(len(values), .5)


def sections(energy, dt, threshold=.315, shortest=20.):
    """Parts of the song that begin where its energy steps up or down, ranked by how loud they are. Pure."""
    reach = max(1, int(2/dt))
    total = np.r_[0., np.cumsum(energy)]
    step = np.zeros(len(energy))
    at = np.arange(reach, len(energy)-reach+1)
    at = at[at < len(energy)]
    step[at] = abs(total[at+reach]-2*total[at]+total[at-reach])/reach
    starts, least = [0], max(1, int(shortest/dt))
    if len(step) and step.max() >= 1e-4:
        step /= step.max()
        for i in range(1, len(step)-1):
            if step[i] >= threshold and step[i-1] < step[i] >= step[i+1] and i-starts[-1] >= least:
                starts.append(i)
    if len(starts) > 1 and len(energy)-starts[-1] < least:
        starts.pop()
    ranked, parts = np.sort(energy), []
    for start, end in zip(starts, (*starts[1:], len(energy))):
        mean = float(energy[start:end].mean())
        rank = (np.searchsorted(ranked, mean)+np.searchsorted(ranked, mean, "right"))/2/len(ranked)
        parts.append(dict(start_t=round(start*dt, 4), end_t=round(end*dt, 4), mean_energy=round(mean, 4),
                          climax_score=round(float(rank), 4)))
    return parts


def measure(source):
    """Notes, beats and parts of the recording in source, a path or binary stream. Empty for less than 50 ms.

    source_onsets: when (t), how strong (0–1), in which band (0 bass, 1 middle, 2 high) and whether a drum
    ("perc") or a melody ("harmonic") begins. energy and band_energy: loudness every window_dt seconds."""
    import soundfile as sf

    with sf.SoundFile(source) as audio:
        samples = _mono(audio)
    windows = len(samples)//WINDOW
    if not windows:
        return {}
    dt, step = WINDOW/RATE, FLUX_HOP/RATE
    loudness = np.sqrt((samples[:windows*WINDOW].reshape(-1, WINDOW).astype(float)**2).mean(axis=1))
    drums, tones = _split(samples)
    rise, level = _rises(drums, windows*4)
    struck = _above_surroundings(rise, PERCUSSIVE, step)
    sung = _above_surroundings(_rises(tones, windows*4)[0], HARMONIC, step)
    bpm, confidence, beats = _beats(struck.sum(axis=0), step)
    # About a second to both sides: the rise of a chorus, not its beat.
    energy = _stretched(_mean_around(loudness, 21))
    onsets = _onsets(struck, step, "perc", PERCUSSIVE_GAP_S) + _onsets(sung, step, "harmonic", HARMONIC_GAP_S, MELODY_SHARE)
    return dict(window_dt=dt, duration=windows*dt, energy=energy.round(4).tolist(),
                # Every fourth step of the rises covers exactly one window of the loudness.
                band_energy=[_stretched(_mean_around(band[2::4], 21)).round(4).tolist() for band in level],
                bpm=round(bpm, 3), beat_confidence=round(confidence, 4), beat_times=beats,
                source_onsets=sorted(onsets, key=lambda o: o["t"]), sections=sections(energy, dt))

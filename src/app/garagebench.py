"""One offline Kunos drag-strip practice with automatic or driver-operated measurements."""
from dataclasses import dataclass
import math
from pathlib import Path
import secrets
import shutil
import struct
import threading
import time

from app import debugapp, multiplayer
from app.paths import SRC

APP = Path("apps/lua/Map2LapBench")
FRAME = struct.Struct("<43f")  # One row in the ACP bridge, native/acplugin/bench.h.
# Suppress tyre and suspension jitter at rest. No launch rollout is subtracted.
STOP = .1  # km/h
_lock = threading.Lock()
_current = None


@dataclass
class Sample:
    time: float
    speed: float
    rpm: float
    gear: float
    powered: float
    brake: float
    x: float
    z: float
    jump: float
    wheel: list
    instruments: list

    def dashboard(self):
        """Return live instruments without adding them to every replay point. Pure."""
        gas, longitudinal_g, boost, clutch, *temperatures = self.instruments
        return dict(pedals=[gas, self.brake], longitudinalG=longitudinal_g,
                    boostBar=boost if boost >= 0 else None,
                    clutchSlipRpm=clutch if clutch >= 0 else None, tyreCoreC=temperatures)

    def values(self):
        """Instruments and wheel angular speeds shared by the live view and replay. Pure."""
        return dict(speed=self.speed, rpm=self.rpm, poweredSpeed=self.powered, spin=self.wheel[::5], gear=int(self.gear))

    def point(self, start):
        """A playback frame at seconds since start. Pure."""
        return dict(time=self.time-start, **self.values())

    def wheels(self):
        """One reading per corner, in AC order FL/FR/RL/RR. Pure."""
        return [dict(load=self.wheel[i+1], camber=self.wheel[i+2], toe=self.wheel[i+3], travel=self.wheel[i+4]*1000)
                for i in range(0, 20, 5)]


class Run:
    """One continuous pass. A return to the pits cannot supply a missing stop."""

    def __init__(self):
        self.previous = None
        self._reset()

    def _reset(self):
        """Discard a broken pass before accepting measurements from a new one."""
        self.still = self.start = self.at40 = self.at80 = None
        self.from_rest = False
        self.zero = self.rolling = self.distance = self.braking = None
        self.zero_to_200 = self.eighty_to_160 = None
        self.slip = self.peak_slip = None
        self.assists = {}
        self.last_active = {}
        self.top = 0
        self.trace = []
        self.wheels = []
        self.wheels_at_100 = []
        self.step = .05  # retain 20 Hz for the replay and use every frame for timing

    def feed(self, row):
        """Read a complete telemetry row from Map2LapBench.lua."""
        try:
            values = list(map(float, row.split()))
        except ValueError:
            values = []
        if len(values) != FRAME.size//4 or not all(map(math.isfinite, values)):
            self.previous = None
            return
        self.sample(values)

    def sample(self, values):
        """Accept one validated physics snapshot from either session transport."""
        # A completed braking test belongs to this launch, including after returning to pits.
        if self.braking is not None:
            return
        now = Sample(*values[:9], values[9:29], values[35:])
        old = self.previous
        if old is not None:
            dt = now.time-old.time
            distance = math.hypot(now.x-old.x, now.z-old.z)
            # Ignore jumps or long gaps. One metre covers body motion around the CG.
            if (not 0 < dt <= .25 or distance > 1+max(old.speed, now.speed)*dt/3.6
                    or now.jump or now.gear < 0):
                old = None
            elif self.start is not None and old.speed <= STOP < now.speed:
                # The suspension can move the chassis briefly when AC spawns the car.
                # Preserve the settled wheels immediately preceding the real launch.
                settled = self.still is not None and old.time-self.still >= 1
                self._reset()
                if settled:
                    self.wheels = old.wheels()
        if old is None:
            self._reset()
        elif now.speed > STOP or self.start is not None:
            self._moving(old, now, dt, distance)
        if now.speed > STOP:
            self.still = None
        else:
            if self.still is None:
                self.still = now.time
            if now.time-self.still >= 1 and not self.wheels:
                self.wheels = now.wheels()
        self._traction(now, values[29:33], values[33:35])
        self.previous = now
        self.top = max(self.top, now.speed)

    def _traction(self, now, slip, aids):
        """Keep signed AC ratios per wheel and brief TC/ABS pulses between polls."""
        # Near zero speed the ratio is dominated by the small denominator and tyre jitter.
        self.slip = slip if now.speed >= 5 else None
        if self.slip:
            self.peak_slip = [max(a,b,key=abs) for a,b in zip(self.peak_slip or slip, slip)]
        for name, state in zip(("tc","abs"),aids):
            if state > 0:
                self.last_active[name] = now.time
            # The live dashboard polls every 350 ms. Keep short interventions visible.
            recent = now.time-self.last_active.get(name,-math.inf) < .5
            self.assists[name] = "off" if state < 0 else "active" if recent else "ready"

    def _moving(self, old, now, dt, distance):
        """Time upward crossings and accumulate only the measured path under braking."""
        if self.start is None:
            self.start = old.time
            self.trace.append(old.point(self.start))
            self.from_rest = old.speed <= STOP
        def crossing(speed):
            """Interpolate the time of a speed crossing within this pair of samples. Pure."""
            return old.time + dt*(speed-old.speed)/(now.speed-old.speed)

        if old.speed < 40 <= now.speed:
            self.at40 = crossing(40)
        if old.speed < 80 <= now.speed:
            self.at80 = crossing(80)
            if self.at40 is not None and self.rolling is None:
                self.rolling = self.at80 - self.at40
        if self.from_rest and old.speed < 100 <= now.speed and self.zero is None:
            self.zero = crossing(100) - self.start
            self.wheels_at_100 = now.wheels()
        if self.at80 is not None and old.speed < 160 <= now.speed and self.eighty_to_160 is None:
            self.eighty_to_160 = crossing(160) - self.at80
        if self.from_rest and old.speed < 200 <= now.speed and self.zero_to_200 is None:
            self.zero_to_200 = crossing(200) - self.start

        if old.speed > 80 >= now.speed and old.brake > 0 and now.brake > 0:
            self.distance = distance*(80-now.speed)/(old.speed-now.speed)
        elif self.distance is not None:
            if now.speed > 80 or (now.brake <= 0 and now.speed > STOP):
                self.distance = None
            else:
                self.distance += distance
        if now.speed <= STOP and self.distance is not None:
            self.braking = self.distance
            self.distance = None
        if old.speed > STOP or now.speed > STOP:
            point = now.point(self.start)
            if point["time"]-self.trace[-1]["time"] >= self.step or now.speed <= STOP:
                if len(self.trace) >= 299:
                    self.trace = self.trace[::2]
                    self.step *= 2
                self.trace.append(point)

    def readout(self):
        """Snapshot for a poll during or after AC. Pure."""
        now = self.previous
        point = now.values() if now else dict(speed=0, rpm=0, gear=0, poweredSpeed=0, spin=[])
        if now:
            point.update(now.dashboard())
        trace = self.trace.copy()
        if trace and now and now.speed > STOP and trace[-1]["time"] < now.time-self.start:
            trace.append(now.point(self.start))
        return dict(**point, **self.assists, slip=self.slip, peakSlip=self.peak_slip,
                    tcUsed="tc" in self.last_active, absUsed="abs" in self.last_active,
                    trace=trace, wheels=self.wheels, wheelsAt100=self.wheels_at_100,
                    liveWheels=now.wheels() if now else [],
                    zeroTo200=self.zero_to_200, eightyTo160=self.eighty_to_160,
                    zeroTo100=self.zero, fortyTo80=self.rolling, brake80=self.braking, topSpeed=self.top)


class Session:
    def __init__(self, ac, race, model, mode, test):
        self.folder = Path(ac)/APP
        self.race = Path(race)
        self.model = model
        self.mode = mode
        self.test = test
        self.token = secrets.token_hex(16)
        self.path = self.folder/(self.token+".drive")
        self.state = self.path.with_suffix(".state")
        self.cancel = self.path.with_suffix(".cancel")
        self.phase = "starting"
        self.message = ""
        self.launched = time.monotonic()
        self.armed = self.folder/"armed"
        self.run = Run()
        self.headless = False
        self.offset = 0
        self.finished = False

    def install(self):
        """Arm our own Lua app once. A normal Play session has no matching token."""
        if self.folder.exists() and not debugapp.ours(self.folder):
            raise ValueError("The Map2LapBench folder belongs to another AC app.")
        shutil.copytree(Path(SRC, "acapp/Map2LapBench"), self.folder, dirs_exist_ok=True)
        self.armed.write_text(self.token, encoding="ascii")

    def cleanup(self):
        """Release only this app's owned files."""
        self.finished = True
        try:
            for path in (self.path, self.state, self.cancel):
                path.unlink(missing_ok=True)
            if self.armed.is_file() and self.armed.read_bytes() in (b"", self.token.encode()):
                self.armed.unlink()
        except OSError:
            pass  # An external reader on Windows can hold the file during exit.

    def _phase(self):
        """Read a transition from the app. A requested cancellation wins over a late result."""
        if self.phase == "cancelled":
            return
        try:
            phase, _, message = self.state.read_text(encoding="utf-8").partition("\n")
        except (OSError, UnicodeError):
            return
        if phase in ("starting", "settling", "accelerating", "braking", "finishing", "failed", "cancelled"):
            self.phase, self.message = phase, message.strip()

    def _finish(self):
        """Only verified complete passes qualify for a new comparison."""
        self.cleanup()
        if self.phase in ("failed", "cancelled"):
            return
        requirements = {
            "full": (self.run.zero is not None and self.run.braking is not None,
                     "Reach 100 km/h and brake from 80 km/h to rest."),
            "zeroTo100": (self.run.zero is not None, "Accelerate from rest to 100 km/h."),
            "fortyTo80": (self.run.rolling is not None, "Accelerate through 40 and 80 km/h."),
            "zeroTo200": (self.run.zero_to_200 is not None, "Accelerate from rest to 200 km/h."),
            "eightyTo160": (self.run.eighty_to_160 is not None, "Accelerate through 80 and 160 km/h."),
            "brake80": (self.run.top >= 90 and self.run.braking is not None,
                        "Reach 90 km/h and hold the brake from above 80 km/h to rest."),
        }
        complete, hint = requirements[self.test]
        if self.phase != "finishing" or not complete:
            self.phase = "failed"
            self.message = ("Incomplete run. "+hint if self.run.previous else
                            "No physics data received. Check the AC plugin and CSP." if self.headless else
                            "No telemetry received. Check that CSP Lua apps are enabled.")

    def poll(self):
        """Read each complete row once and freeze the run after Play restores race.ini."""
        if not self.finished:
            done = not multiplayer.pending(self.race)
            self._phase()
            try:
                with self.path.open("rb") as stream:
                    stream.seek(self.offset)
                    if self.headless:
                        raw = stream.read()
                        size = len(raw) - len(raw) % FRAME.size
                        for values in FRAME.iter_unpack(raw[:size]):
                            if all(map(math.isfinite,values)):
                                self.run.sample(values)
                            else:
                                self.run.previous = None
                        self.offset += size
                    else:
                        for line in stream:
                            if not line.endswith(b"\n"):
                                break
                            self.run.feed(line)
                            self.offset += len(line)
            except (FileNotFoundError, PermissionError):
                pass
            if done:
                self._finish()
        data = self.run.readout()
        if self.finished:
            status = "ready" if self.phase == "finishing" else "empty"
        else:
            status = "starting" if self.phase == "starting" else "driving"
        if self.message:
            data["message"] = self.message
        elif self.phase == "starting" and time.monotonic()-self.launched > 90:
            data["message"] = ("Waiting for AC physics." if self.headless else
                               "Waiting for CSP. If AC is already open, close it and enable CSP Lua apps.")
        return dict(data, status=status, phase=self.phase, model=self.model, mode=self.mode, test=self.test)


def launch(ac, race, ini, start, mode="auto", test="full", *, model=None):
    """Start a temporary Practice with one run token, under the Play lock."""
    global _current
    with _lock:
        if _current and not _current.finished:
            _current.cleanup()
        # The Lua app verifies AC's actual temporary ID from race.ini. Results
        # stay with the selected Garage car across the draft's lifetime.
        session = Session(ac, race, model or ini["RACE"]["MODEL"], mode, test)
        session.headless = ini.get("RACE", "__MAP2LAP_HEADLESS", fallback="") == "1"
        session.install()
        ini["RACE"]["__MAP2LAP_BENCH"] = session.token
        ini["RACE"]["__MAP2LAP_BENCH_MODE"] = mode
        ini["RACE"]["__MAP2LAP_BENCH_TEST"] = test
        # A stale launch after a crash must not automatically drive a later session.
        # Allow a cold AC start and shader compilation on slower disks.
        ini["RACE"]["__MAP2LAP_BENCH_EXPIRES"] = str(int(time.time())+300)
        try:
            start()
        except Exception:
            session.cleanup()
            raise
        _current = session
        return session.token


def cancel(token):
    """Ask the app to release the controls and exit its own Practice, including during loading."""
    with _lock:
        if not _current or _current.token != token or _current.finished:
            raise ValueError("This test bench session has ended.")
        _current.cancel.write_text(token, encoding="ascii")
        _current.phase = "cancelled"
        _current.message = "Test cancelled." if _current.headless else "Test cancelled. Close AC if it stays open."
        return {"ok": True}


def result(token):
    """Poll the active test drive for this Garage window."""
    with _lock:
        if not _current or _current.token != token:
            raise ValueError("This test bench session has ended.")
        return _current.poll()

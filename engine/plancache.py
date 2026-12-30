"""Road plans shared between the server's processes.

A cell's road plans (grading._Planner._plan_cell: the profiles, the kept carriageways, the tunnels' covers and open
sections) are a pure function of the cell, the map data and elevation, and the grading settings (in the frame of the
cell's planning region, geotiles.PLAN_Z: no anchor in them since, so every anchor reads them), and
every process that grades needs them: both terrain-block processes (each warmed the cells ahead of the player for
itself) and the road-tile processes. On a Steam Deck a fresh place's teleport spent ~300 CPU-s planning the same
cells up to four times over, of ~1000 CPU-s for its whole world on four cores. Now the first process to plan a cell
writes it here; the others read it, or wait while one is planning it (a lock file) instead of planning it again.

The files: <cache>/plans/<run>/<signature>/<z>_<x>_<y>.npz, the arrays as npz (no pickle) and the
rest as JSON (Spec as its fields). One server run's own (RUN_ENV, set by earthd before its workers start): a plan made
while some elevation was missing stays out of the next run, and this run's others read it too, with that mark: one plan
per cell, not a step at the seam between two processes' tiles. A stale lock (xproc.STALE_S: a process that died planning)
is taken over; a wait longer than WAIT_S plans the cell here as before; a process waits only for a planner at least as
favoured as itself (xproc.once). Old runs' folders go at server start (prune).

A build is one run of its own (one_run): planning a cell in each of its 31 processes was 33 % of the tile phase, 20 % of the
scenery (A2 52 -> 32 s).
"""
import json
import os
import shutil
import threading
import time
from contextlib import contextmanager

import numpy as np

import buildtrace
import xproc

WAIT_S = 90.0
KEEP_S = 6 * 3600.0         # run folders untouched this long are removed (prune)
RUN_ENV = "BNGE_PLAN_RUN"


def _pack(arrays, g, items):
    """items (arrays of one dtype, shape (n_i, ...)) as one array g (concatenated along the first axis) and g_n
    (the n_i); a dtype per group, as the plans make them (exact round trip)."""
    items = [np.asarray(x) for x in items]
    arrays[g + "_n"] = np.array([len(x) for x in items], np.int64)
    if items:
        if len({(x.dtype.str, x.shape[1:]) for x in items}) != 1:
            raise ValueError(f"plancache: mixed arrays in {g}")
        arrays[g] = np.concatenate(items)


def _split(f, g):
    n = f[g + "_n"]
    if not len(n):
        return []
    return np.split(f[g], np.cumsum(n)[:-1])


@contextmanager
def one_run(cache_dir):
    """While it lasts, the processes started share their plans, under a new name: a run's folder doesn't know the code, so
    the same name after a code change would give the old plans. The folder goes after; one left by a killed build goes by its
    pid (drop_runs: the page's Stop), else with KEEP_S, at the next. A name set from outside (RUN_ENV) stays, with its
    folder."""
    if os.environ.get(RUN_ENV):
        yield
        return
    root = os.path.join(cache_dir, "plans")
    prune(root)
    name = f"{os.getpid()}_{time.time_ns()}"
    os.environ[RUN_ENV] = name
    try:
        yield
    finally:
        del os.environ[RUN_ENV]
        shutil.rmtree(os.path.join(root, name), ignore_errors=True)


FRAMES = "r19-fork-v812"  # invalidate old grading plans; keep source-map cache


def drop_runs(cache_dir, pid):
    """Remove the run folders under cache_dir that process pid started (one_run names them <pid>_<ns>): a build ended
    from outside (Stop kills it) never reaches the end of its one_run. Returns how many went."""
    root = os.path.join(cache_dir, "plans")
    try:
        names = [n for n in os.listdir(root) if n.startswith(f"{int(pid)}_")]
    except OSError:
        return 0
    for name in names:
        shutil.rmtree(os.path.join(root, name), ignore_errors=True)
    return len(names)


def run_dir(cache_dir):
    """The folder of this run's shared files under cache_dir, or None outside a run. Pure but for the environment."""
    run = os.environ.get(RUN_ENV)
    return os.path.join(cache_dir, "plans", run) if run else None


def for_grader(cache_dir, grader, widths, wet):
    """The PlanCache of a grading.Grader (any anchor's: the plans are its store's, in the planning regions' frames;
    settings that change plans in the signature), or None outside a server run. Complete plans are kept in the revisit
    cache too (persist): a place's next visit (a game started where it was left, or anchored anywhere near) reads them
    instead of planning again."""
    root = run_dir(cache_dir)
    if root is None:
        return None
    md = getattr(grader, "md", None)
    urban = getattr(getattr(grader, "store", None), "urban", None)
    signature = f"w{int(widths is not None)}s{int(wet is not None)}u{int(urban is not None)}"
    # A legacy plan must never satisfy an experimental spline build, even
    # under an externally shared BNGE_PLAN_RUN. Revisit also fingerprints it.
    signature += "g1" if os.environ.get("M2L_EXPERIMENT_SPLINE", "off") == "on" else "g0"
    pc = PlanCache(root, signature)
    pc.persist = (cache_dir, (FRAMES, pc.signature,
                              md.versions() if md is not None and hasattr(md, "versions") else None))
    return pc


class PlanCache:
    def __init__(self, root, signature):
        self.dir = os.path.join(root, FRAMES, signature)
        self.signature = signature
        self.persist = None     # (cache dir, key parts) of the revisit cache's copy (for_grader), or None
        self.stats = {"read": 0, "written": 0, "waited": 0, "wait_s": 0.0}
        self._lock = threading.Lock()

    def _path(self, key):
        return os.path.join(self.dir, f"{int(key[0])}_{int(key[1])}_{int(key[2])}.npz")

    def load(self, key):
        """(plans, keeps, covers, opens) of cell key from the cache, or None."""
        from grading import Plan, TUNNEL_TAG
        from roads import Spec
        try:
            src = self._path(key)
            if not os.path.exists(src):
                src = self._kept(key)
                if src is None:
                    return None
            with np.load(src, allow_pickle=False) as f:
                meta = json.loads(bytes(f["meta"]).decode("utf-8"))
                lists = {g: _split(f, g) for g in ("p", "z", "c", "k", "v", "o")}
                lists["b"] = _split(f, "b") if "b_n" in f.files else []
        except (OSError, ValueError, KeyError, TypeError):
            return None
        plans, cuts, banks = [], iter(lists["c"]), iter(lists["b"])
        for m, xy, z in zip(meta["plans"], lists["p"], lists["z"]):
            pl = Plan(xy, z, m["half"], tuple(m["abut"]), next(cuts) if m["cut"] else None, m["road_half"])
            pl.portal_keys = list(m.get("portal_keys", (None, None)))
            pl.fork_peers = list(m.get("fork_peers", (None, None)))
            pl.portals = [None if e is None else np.asarray(e, np.float64) for e in m.get("portals", (None, None))]
            pl.rid, pl.max_wall = m["rid"], m["max_wall"]
            pl.bank = next(banks) if m.get("bank") else None
            pl.free = tuple(bool(v) for v in m.get("free", (False, False)))
            pl.under = tuple(bool(v) for v in m.get("under", (False, False)))
            pl.beyond = tuple(None if v is None else float(v) for v in m.get("beyond", (None, None)))
            pl.tunnel = TUNNEL_TAG in m["fid"]
            plans.append((m["fid"], pl))
        keeps = list(zip(lists["k"], meta["keeps"]))
        covers = lists["v"]
        opens = [(xy, Spec(**{**sp, "sides": tuple(sp["sides"]) if sp.get("sides") is not None else None}))
                 for xy, sp in zip(lists["o"], meta["opens"])]   # (JSON gave sides back as a list)
        if meta.get("fault"):
            import revisit
            revisit.fault()
        buildtrace.plan("plan_read" if isinstance(src, str) else "plan_kept", key, src)
        with self._lock:
            self.stats["read"] += 1
        return plans, keeps, covers, opens

    def _revisit_key(self, key):
        import revisit
        return revisit.key("plans", *self.persist[1], (int(key[0]), int(key[1]), int(key[2])))

    def _where(self, key):
        """revisit.where of cell key's plans (the map's cache view), or None."""
        import mapcells
        import revisit
        try:
            w, s, e, n = mapcells.CellKey(int(key[0]), int(key[1]), int(key[2])).bounds()
            _frames, sig, versions = self.persist[1]
            # (the sidecar's place: the cell's own centre, no anchor)
            return revisit.where((s + n) / 2, (w + e) / 2, s, w, n, e, revisit.sig(plans=sig, md=versions))
        except Exception:
            return None

    def _kept(self, key):
        """The revisit cache's copy of cell key's plans (a file-like npz), or None."""
        if self.persist is None:
            return None
        import io
        import revisit
        got = revisit.load(self.persist[0], "plans", self._revisit_key(key))
        if got is None or "plans.npz" not in got[0]:
            return None
        return io.BytesIO(got[0]["plans.npz"])

    def store(self, key, plans, keeps, covers, opens, persist=False, fault=False):
        """Write cell key's plans for the run's other processes; persist: also into the revisit cache (complete plans:
        nothing they read failed or was missing, Grader._plan_cell); fault: something failed or was missing while they
        were made, so each process reading them marks that too (revisit.fault), as the one that made them did."""
        meta = {"fault": bool(fault),
                "plans": [{"fid": fid, "half": p.half, "abut": list(p.abut), "road_half": p.road_half,
                           "rid": int(p.rid), "max_wall": float(p.max_wall), "cut": p.cut is not None,
                           "bank": getattr(p, "bank", None) is not None,
                           "portal_keys": p.portal_keys,
                           "fork_peers": p.fork_peers,
                           "portals": [None if e is None else e.tolist() for e in p.portals],
                           "free": [bool(v) for v in getattr(p, "free", (False, False))],
                           "under": [bool(v) for v in getattr(p, "under", (False, False))],
                           "beyond": [None if v is None else float(v) for v in getattr(p, "beyond", (None, None))]}
                          for fid, p in plans],
                "keeps": [float(hw) for _xy, hw in keeps],
                "opens": [{k: (v.item() if hasattr(v, "item") else v) for k, v in sp._asdict().items()}
                          for _xy, sp in opens]}
        arrays = {"meta": np.frombuffer(json.dumps(meta).encode("utf-8"), np.uint8)}
        try:
            _pack(arrays, "p", [p.xy for _f, p in plans])
            _pack(arrays, "z", [p.z for _f, p in plans])
            _pack(arrays, "c", [p.cut for _f, p in plans if p.cut is not None])
            _pack(arrays, "b", [p.bank for _f, p in plans if getattr(p, "bank", None) is not None])
            _pack(arrays, "k", [xy for xy, _hw in keeps])
            _pack(arrays, "v", covers)
            _pack(arrays, "o", [xy for xy, _sp in opens])
            p = self._path(key)
            os.makedirs(self.dir, exist_ok=True)
            tmp = f"{p}.{os.getpid()}.{threading.get_ident()}.tmp"
            with open(tmp, "wb") as fh:
                np.savez(fh, **arrays)
            os.replace(tmp, p)
            buildtrace.plan("plan_made", key, p, "fault" if fault else "")
            if persist and self.persist is not None:
                import revisit
                with open(p, "rb") as fh:
                    revisit.store(self.persist[0], "plans", self._revisit_key(key), {"plans.npz": fh.read()},
                                  where=self._where(key))
        except (OSError, ValueError, TypeError):
            return False
        with self._lock:
            self.stats["written"] += 1
        return True

    def claim(self, key):
        """Before planning cell key: (state, False) when it is in the cache (or another process planned it while we
        waited); (None, True) when this process plans it (call release after store); (None, False) when it plans it
        without the lock (xproc.once)."""
        t0 = time.monotonic()

        def waiting():
            with self._lock:
                self.stats["waited"] += 1
        got, mine = xproc.once(self._path(key) + ".lock", lambda: self.load(key), WAIT_S, on_wait=waiting)
        if got is not None and time.monotonic() - t0 > xproc.POLL_S:
            with self._lock:
                self.stats["wait_s"] += time.monotonic() - t0
        return got, mine

    def release(self, key):
        xproc.release(self._path(key) + ".lock")


def _newest(d, depth=2):
    """The newest mtime of folder d and the folders up to depth levels below it (a run's anchor and signature
    folders: new cells change only their own folder's time)."""
    t = os.path.getmtime(d)
    if depth:
        try:
            with os.scandir(d) as it:
                for e in it:
                    if e.is_dir(follow_symlinks=False):
                        t = max(t, _newest(e.path, depth - 1))
        except OSError:
            pass
    return t


def prune(root, keep_s=KEEP_S, now=None):
    """Remove the run folders under root not written to for keep_s (server start)."""
    now = time.time() if now is None else now
    try:
        names = os.listdir(root)
    except OSError:
        return 0
    n = 0
    for name in names:
        d = os.path.join(root, name)
        try:
            if now - _newest(d) > keep_s:
                shutil.rmtree(d, ignore_errors=True)
                n += 1
        except OSError:
            continue
    return n

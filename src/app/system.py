"""What differs between Windows and Linux: where Steam and AC's Documents folder are, whether a program runs, ending a
build with its worker processes, starting Steam and AC, the folder picker, free memory.

On Linux AC is the Windows game run by Proton: its Documents folder (race.ini) lies in its Proton prefix
(steamapps/compatdata/244210 of the library AC is in), and acs.exe starts through Proton's own script, the way Steam
starts games.
"""
import os
from pathlib import Path
import re
import shutil
import signal
import subprocess
import time

WIN = os.name == "nt"
AC_APPID = "244210"
STEAM_DEFAULT = r"C:\Program Files (x86)\Steam" if WIN else os.path.expanduser("~/.local/share/Steam")
# Linux: where Steam installs itself (the native package, its ~/.steam links, Flatpak, Snap)
LINUX_STEAMS = ("~/.local/share/Steam", "~/.steam/steam", "~/.steam/root",
                "~/.var/app/com.valvesoftware.Steam/.local/share/Steam", "~/snap/steam/common/.local/share/Steam")
# Linux: Steam's registry file (ActiveProcess/ActiveUser, as in Windows' registry), native and Flatpak
LINUX_REGISTRY = ("~/.steam/registry.vdf", "~/.var/app/com.valvesoftware.Steam/.steam/registry.vdf")
# Popen arguments: the build runs in a process group of its own, so Stop ends it with its worker processes (kill_tree)
GROUP = {} if WIN else {"start_new_session": True}


def _unique(paths):
    """Existing folders, each once (~/.steam/steam is a link to ~/.local/share/Steam). Pure."""
    out, seen = [], set()
    for p in paths:
        real = os.path.realpath(p)
        if os.path.isdir(p) and real not in seen:
            seen.add(real)
            out.append(p)
    return out


def steam_roots():
    """Steam's folders: Windows from the registry (else the default), Linux the ones that exist."""
    if not WIN:
        return _unique(os.path.expanduser(p) for p in LINUX_STEAMS)
    steam = STEAM_DEFAULT
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam") as k:
            steam = os.path.normpath(winreg.QueryValueEx(k, "SteamPath")[0])
    except OSError:
        pass
    return [steam]


def steam_libraries():
    """The Steam libraries: every Steam folder and the libraries its libraryfolders.vdf lists."""
    libs = []
    for steam in steam_roots():
        libs.append(steam)
        try:
            with open(os.path.join(steam, "steamapps", "libraryfolders.vdf"), encoding="utf-8") as f:
                libs += [p.replace("\\\\", "\\") for p in re.findall(r'"path"\s+"([^"]+)"', f.read())]
        except OSError:
            pass
    return _unique(libs)


def compatdata(ac):
    """Linux: AC's Proton prefix folder (steamapps/compatdata/244210 next to steamapps/common/assettocorsa; else in
    another library, for an AC folder set by hand)."""
    near = os.path.join(os.path.dirname(os.path.dirname(os.path.normpath(ac))), "compatdata", AC_APPID)
    if os.path.isdir(near):
        return near
    for lib in steam_libraries():
        p = os.path.join(lib, "steamapps", "compatdata", AC_APPID)
        if os.path.isdir(p):
            return p
    return near


def documents(ac):
    """The Documents folder AC uses: Windows' own (also when it was moved, e.g. to OneDrive); on Linux the one in
    AC's Proton prefix."""
    if not WIN:
        return os.path.join(compatdata(ac), "pfx", "drive_c", "users", "steamuser", "Documents")
    import ctypes
    buf = ctypes.create_unicode_buffer(260)
    if ctypes.windll.shell32.SHGetFolderPathW(None, 5, None, 0, buf) == 0:     # (CSIDL_PERSONAL)
        return buf.value
    return os.path.join(os.path.expanduser("~"), "Documents")


def _processes():
    """Linux: (pid, name, command line) of every process; the name is the program's file name (Proton's processes:
    acs.exe, from their Windows path)."""
    for pid in os.listdir("/proc"):
        if not pid.isdigit():
            continue
        try:
            with open(f"/proc/{pid}/cmdline", "rb") as f:
                cmd = f.read().decode("utf-8", "replace").split("\0")
            with open(f"/proc/{pid}/comm", encoding="utf-8", errors="replace") as f:
                comm = f.read().strip()
        except OSError:
            continue
        name = re.split(r"[\\/]", cmd[0])[-1] if cmd[0] else comm
        yield int(pid), name, " ".join(cmd)


def _tasklist(query):
    """Run a Windows process query without opening a console for each poll of the detached drive watcher."""
    # (tasklist answers in the console code page, with umlauts on German Windows: cp850 output wasn't readable as
    # Python's cp1252 and the check crashed as soon as AC wasn't running)
    return subprocess.run(["tasklist", "/FI", query, "/NH"], capture_output=True, text=True, encoding="oem",
                          errors="replace", creationflags=subprocess.CREATE_NO_WINDOW).stdout or ""


def running(exe):
    """Whether a program runs (acs.exe, steam.exe; on Linux steam.exe is Steam's own "steam")."""
    if not WIN:
        want = "steam" if exe.lower() == "steam.exe" else exe.lower()
        return any(name.lower() == want for _, name, _ in _processes())
    return exe.lower() in _tasklist(f"IMAGENAME eq {exe}").lower()


def is_python(pid):
    """Whether process pid still runs and is a Python, under its own name or ours (app.named): a build left over from an
    earlier server."""
    if not WIN:
        try:
            with open(f"/proc/{int(pid)}/cmdline", "rb") as f:
                return b"python" in f.read().lower()
        except (OSError, ValueError):
            return False
    out = _tasklist(f"PID eq {pid}")
    return str(pid) in out and ("python" in out.lower() or "map2lap" in out.lower())


def kill_tree(pid):
    """End process pid with the processes it started (a build started with GROUP and its workers)."""
    if WIN:
        subprocess.run(["taskkill", "/T", "/F", "/PID", str(pid)], capture_output=True)
        return
    try:
        os.killpg(int(pid), signal.SIGKILL)
    except (OSError, ValueError):
        pass


def _logged_on(log, offline=False):
    """The account a Steam connection log (logs/connection_log.txt) ends signed in with, else 0: its last state line,
    e.g. "[Logged On, 4, 7] [U:1:155752522] ...", is "Logged On". offline: the last line's account in any state
    (Steam in offline mode, or signed out because the account went online on another machine). Pure."""
    states = re.findall(r"\] \[([A-Za-z ]+), [^\]]*\] \[U:1:(\d+)\]", log)
    return int(states[-1][1]) if states and (offline or states[-1][0] == "Logged On") else 0


def steam_user(offline=False):
    """Signed-in Steam user (ActiveProcess/ActiveUser in the registry); 0: Steam isn't running or is still signing in.
    Linux' Steam writes no ActiveUser into registry.vdf (only SteamPID): there its connection log says it (_logged_on).
    offline: also the account of a Steam that runs offline (one account on two machines is online on one only)."""
    if not WIN:
        for p in LINUX_REGISTRY:
            try:
                with open(os.path.expanduser(p), encoding="utf-8", errors="replace") as f:
                    m = re.search(r'"ActiveUser"\s+"(\d+)"', f.read())
            except OSError:
                continue
            if m and int(m.group(1)):
                return int(m.group(1))
        for steam in steam_roots():
            try:
                with open(os.path.join(steam, "logs", "connection_log.txt"), encoding="utf-8", errors="replace") as f:
                    f.seek(max(0, os.fstat(f.fileno()).st_size - 65536))     # (the end: the log grows for weeks)
                    user = _logged_on(f.read(), offline)
            except OSError:
                continue
            if user:
                return user
        return 0
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam\ActiveProcess") as k:
            return int(winreg.QueryValueEx(k, "ActiveUser")[0])
    except OSError:
        return 0


def _steam_command():
    """The command that starts Steam: its exe from the registry; on Linux "steam", else Flatpak's."""
    if not WIN:
        if shutil.which("steam"):
            return ["steam"]
        if shutil.which("flatpak") and os.path.isdir(os.path.expanduser("~/.var/app/com.valvesoftware.Steam")):
            return ["flatpak", "run", "com.valvesoftware.Steam"]
        return None
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam") as k:
            return [winreg.QueryValueEx(k, "SteamExe")[0]]
    except OSError:
        return [os.path.join(STEAM_DEFAULT, "steam.exe")]


def _detached(cmd, **kw):
    """Start a program that outlives Map2Lap, without a console and without our output."""
    extra = {"creationflags": subprocess.DETACHED_PROCESS} if WIN else {"start_new_session": True}
    return subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                            **extra, **kw)


def ensure_steam(wait_s=90.0):
    """Start Steam if it isn't running and wait until it is signed in (acs.exe without the launcher needs it and
    doesn't start Steam itself); returns True when ready. A Steam that already runs is ready offline too: one account
    on two machines is online on one only, and AC runs on the other with Steam offline."""
    if running("steam.exe") and steam_user(offline=True):
        return True
    if not running("steam.exe"):
        cmd = _steam_command()
        if not cmd:
            return False
        _detached(cmd + ["-silent"])
    end = time.time() + wait_s
    while time.time() < end:
        if running("steam.exe") and steam_user():
            time.sleep(3.0)         # (signed in; a moment more until Steam also accepts games)
            return True
        time.sleep(1.0)
    return False


def proton(ac):
    """Linux: Proton's start script that ran AC last (its prefix's config_info names Proton's files folder); None
    before AC ran once through Proton."""
    try:
        with open(os.path.join(compatdata(ac), "config_info"), encoding="utf-8", errors="replace") as f:
            lines = f.read().splitlines()
    except OSError:
        return None
    for line in lines:
        m = re.match(r"(/.*?)/(files|dist)/", line)
        if m and os.path.isfile(os.path.join(m.group(1), "proton")):
            return os.path.join(m.group(1), "proton")
    return None


def runtime(tool):
    """Linux: the Steam Linux Runtime a Proton folder runs in (its toolmanifest.vdf's require_tool_appid, e.g.
    1628350 = sniper, found through that app's appmanifest in the libraries); None when it needs none or it isn't
    installed."""
    try:
        with open(os.path.join(tool, "toolmanifest.vdf"), encoding="utf-8", errors="replace") as f:
            m = re.search(r'"require_tool_appid"\s+"(\d+)"', f.read())
    except OSError:
        return None
    for lib in steam_libraries() if m else ():
        try:
            with open(os.path.join(lib, "steamapps", f"appmanifest_{m.group(1)}.acf"), encoding="utf-8",
                      errors="replace") as f:
                d = re.search(r'"installdir"\s+"([^"]+)"', f.read())
        except OSError:
            continue
        path = os.path.join(lib, "steamapps", "common", d.group(1)) if d else ""
        if os.path.isfile(os.path.join(path, "_v2-entry-point")):
            return path
    return None


def start_ac(ac, *, weather_effects=True, shuffle=None):
    """Start acs.exe (the race race.ini describes; steam_appid.txt next to it: runs without the launcher). Linux:
    the way Steam starts AC, with acs.exe instead of the launcher: the Proton that ran AC last inside the runtime it
    requires (Proton 9 outside its "sniper" container finds the wrong libraries), with Steam's STEAM_COMPAT_*
    environment (the container mounts the libraries and tool folders it names); without a Proton, Steam starts AC
    (its launcher, or what replaced it)."""
    exe = os.path.join(ac, "acs.exe")
    from app import csp
    from app.paths import SRC
    patch = csp.inspect(ac)
    helper = Path(SRC) / 'bin/weather-worker.exe'
    enabled = patch['status'] == 'installed' and patch['enabled']
    accelerated = weather_effects and helper.is_file() and enabled
    player = helper.with_name('music-worker.exe')
    target = exe if WIN else 'Z:' + exe.replace('/', '\\')
    if shuffle and enabled and player.is_file():
        # Only one helper launches AC. Music passes the game PID to the weather worker when needed.
        relative = Path(shuffle).relative_to(ac).as_posix().replace('/', '\\')
        game = [str(player), target, relative] + (['--weather'] if accelerated else [])
    elif accelerated:
        game = [str(helper), '--launch-ac', target]
    else:
        game = [exe]
    if WIN:
        # SteamAppId tells Steam which game acs.exe is (AC's store id, the same for everyone): without it, or a
        # steam_appid.txt that only Content Manager writes, Steam restarts acs.exe through the launcher's main menu.
        # The helper starts acs.exe as its child, which inherits it.
        env = {**os.environ, "SteamAppId": AC_APPID}
        if len(game) > 1:
            try:
                _detached(game, cwd=ac, env=env)
                return
            except OSError:
                pass  # A blocked/missing helper must not prevent playing with the Lua fallback.
        _detached([exe], cwd=ac, env=env)
        return
    script = proton(ac)
    if script is None:
        _detached((_steam_command() or ["steam"]) + ["-applaunch", AC_APPID])
        return
    tool = os.path.dirname(script)
    run = runtime(tool)
    env = {**os.environ, "SteamAppId": AC_APPID, "SteamGameId": AC_APPID, "STEAM_COMPAT_APP_ID": AC_APPID,
           "STEAM_COMPAT_DATA_PATH": compatdata(ac), "STEAM_COMPAT_INSTALL_PATH": ac,
           "STEAM_COMPAT_CLIENT_INSTALL_PATH": (steam_roots() or [STEAM_DEFAULT])[0],
           "STEAM_COMPAT_LIBRARY_PATHS": ":".join(os.path.join(lib, "steamapps") for lib in steam_libraries()),
           "STEAM_COMPAT_TOOL_PATHS": ":".join(p for p in (tool, run) if p)}
    if patch["status"] == "installed" and patch["enabled"]:
        env["WINEDLLOVERRIDES"] = csp.proton_overrides(env.get("WINEDLLOVERRIDES", ""))
        if shuffle and "WINE_CPU_TOPOLOGY" not in env and (Path(shuffle).parent / "live.txt").is_file():
            # CSP 0.2.11 can crash committing streamed collision on 32-thread Proton hosts.
            # Eight visible CPUs reduce the worker pool for this game only. Keep smaller
            # systems and explicit Wine mappings unchanged.
            try:
                available = sorted(os.sched_getaffinity(0))
            except (AttributeError, OSError):
                available = []
            if len(available) >= 32:
                env["WINE_CPU_TOPOLOGY"] = "8:" + ",".join(map(str, available[:8]))
    # This Windows helper must share AC's Wine namespace: a native Linux PID/mmap cannot own CSP's channel.
    # An open launcher keeps the Wine prefix alive. Waiting for its wineserver to exit would queue
    # the race until the player closes the launcher, including Content Manager installed under its own name.
    verb = "run" if running("AssettoCorsa.exe") or running("Content Manager.exe") else "waitforexitandrun"
    cmd = [script, verb, *game]
    if run:
        cmd = [os.path.join(run, "_v2-entry-point"), f"--verb={verb}", "--"] + cmd
    _detached(cmd, cwd=ac, env=env)


class NoPicker(Exception):
    """The system picker could not run. The folder can still be typed in."""


# Windows' folder picker through PowerShell (the release's embedded Python has no tkinter); a shown, invisible topmost
# owner form puts it in front of the browser (Windows doesn't let a background process bring a window forward: with
# an owner that is never shown the picker opens behind the browser, and every later click waits for it), UTF-8 output
# keeps paths with umlauts intact
BROWSE_PS = (
    "[Console]::OutputEncoding = [Text.Encoding]::UTF8; Add-Type -AssemblyName System.Windows.Forms;"
    "$d = New-Object System.Windows.Forms.FolderBrowserDialog; $d.Description = 'Assetto Corsa folder';"
    "$d.ShowNewFolderButton = $false; if (Test-Path $env:M2L_START) { $d.SelectedPath = $env:M2L_START };"
    "$o = New-Object System.Windows.Forms.Form -Property @{TopMost = $true; ShowInTaskbar = $false; Opacity = 0;"
    " FormBorderStyle = 'None'; StartPosition = 'CenterScreen'; Width = 1; Height = 1};"
    "$o.Show(); $o.Activate();"
    "if ($d.ShowDialog($o) -eq [System.Windows.Forms.DialogResult]::OK) { $d.SelectedPath }; $o.Close()")


def browse_folder(start):
    """The system's folder picker (the page runs on the same machine): Windows' own, on Linux zenity (GNOME and most
    others) or kdialog (KDE); None: cancelled. Raises NoPicker when the picker is unavailable."""
    if WIN:
        cmd, kw = ["powershell", "-NoProfile", "-STA", "-Command", BROWSE_PS], {
            "env": {**os.environ, "M2L_START": start or ""}, "creationflags": subprocess.CREATE_NO_WINDOW}
    elif shutil.which("zenity"):
        cmd, kw = ["zenity", "--file-selection", "--directory", "--title=Assetto Corsa folder"] + (
            [f"--filename={start.rstrip('/')}/"] if start and os.path.isdir(start) else []), {}
    elif shutil.which("kdialog"):
        cmd, kw = ["kdialog", "--title", "Assetto Corsa folder", "--getexistingdirectory",
                   start if start and os.path.isdir(start) else os.path.expanduser("~")], {}
    else:
        raise NoPicker("No folder picker on this system (zenity or kdialog): type the folder's path in the field")
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8-sig", errors="replace", **kw)
    except OSError as e:
        raise NoPicker("Could not open the folder picker. Please type the path instead.") from e
    # Windows cancellation returns success with no path. Linux pickers use exit code 1.
    if r.returncode and (WIN or r.returncode != 1):
        raise NoPicker("Could not open the folder picker. Please type the path instead.")
    path = r.stdout.strip()
    return os.path.normpath(path) if path else None


def free_ram_gb():
    """Free memory in GB (Windows: available physical memory; Linux: MemAvailable), else None."""
    if not WIN:
        try:
            with open("/proc/meminfo", encoding="ascii") as f:
                kb = int(re.search(r"MemAvailable:\s+(\d+)", f.read()).group(1))
            return kb / 2 ** 20
        except (OSError, AttributeError):
            return None
    import ctypes
    try:
        class MEMORYSTATUSEX(ctypes.Structure):
            _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong),
                        ("ullTotalPhys", ctypes.c_ulonglong), ("ullAvailPhys", ctypes.c_ulonglong),
                        ("ullTotalPageFile", ctypes.c_ulonglong), ("ullAvailPageFile", ctypes.c_ulonglong),
                        ("ullTotalVirtual", ctypes.c_ulonglong), ("ullAvailVirtual", ctypes.c_ulonglong),
                        ("ullAvailExtendedVirtual", ctypes.c_ulonglong)]
        m = MEMORYSTATUSEX()
        m.dwLength = ctypes.sizeof(m)
        if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m)):
            return m.ullAvailPhys / 2 ** 30
    except (AttributeError, OSError):
        pass
    return None


def peak_ram_gb():
    """This process's peak memory in GB so far, else None. Linux: VmHWM (its most resident memory); Windows:
    PeakPagefileUsage (its most committed memory: the commit limit is where numpy's allocations fail there)."""
    if not WIN:
        try:
            with open("/proc/self/status", encoding="ascii") as f:
                return int(re.search(r"VmHWM:\s+(\d+)", f.read()).group(1)) / 2 ** 20
        except (OSError, AttributeError):
            return None
    import ctypes
    try:
        class COUNTERS(ctypes.Structure):
            _fields_ = [("cb", ctypes.c_ulong), ("PageFaultCount", ctypes.c_ulong),
                        ("PeakWorkingSetSize", ctypes.c_size_t), ("WorkingSetSize", ctypes.c_size_t),
                        ("QuotaPeakPagedPoolUsage", ctypes.c_size_t), ("QuotaPagedPoolUsage", ctypes.c_size_t),
                        ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t), ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                        ("PagefileUsage", ctypes.c_size_t), ("PeakPagefileUsage", ctypes.c_size_t)]
        c = COUNTERS()
        c.cb = ctypes.sizeof(c)
        k32 = ctypes.windll.kernel32
        k32.GetCurrentProcess.restype = ctypes.c_void_p
        if k32.K32GetProcessMemoryInfo(ctypes.c_void_p(k32.GetCurrentProcess()), ctypes.byref(c), c.cb):
            return c.PeakPagefileUsage / 2 ** 30
    except (AttributeError, OSError):
        pass
    return None


def trust_windows_certificates():
    """Windows: HTTPS (OSRM, Nominatim, GitHub) checks a server's certificate through Windows itself, as the browser
    does, instead of OpenSSL with the roots copied out of Windows' store (truststore). OpenSSL fails on a stale root
    there that Windows replaces when it checks a chain itself: "certificate has expired" for OSRM's Let's Encrypt
    chain while the map loads in the browser. (BeamNG.Earth's map downloads use truststore on their own: netfetch.)
    Once per process, before its first request."""
    if not WIN:
        return
    try:
        import truststore
    except ImportError:
        return
    truststore.inject_into_ssl()

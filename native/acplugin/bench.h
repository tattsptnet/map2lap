/* Offline Garage only. The car script publishes every physics tick in CSP's limited
   mapping. The ACP callback drains batches, even when CSP has no graphics loop. */
API void *OpenFileMappingW(unsigned long, int, const wchar_t *);
API void *MapViewOfFile(void *, unsigned long, unsigned long, unsigned long, size_t);
API int UnmapViewOfFile(const void *);
API void PostQuitMessage(int);
API uint64_t GetTickCount64(void);
API void GetSystemTimeAsFileTime(uint64_t *);

typedef struct {
    volatile uint32_t written, read, active, done, change;
    char status[256];
    // At 333 Hz this covers 1.5 s of stalled disk IO. Never overwrite unread frames.
    float frames[512][43];
} Bench;

static Bench *bench;
static wchar_t bench_channel[96], bench_path[120], bench_state[120], bench_cancel[120];
static char bench_token[32];
static void *bench_mapping;
static uint64_t bench_since;
static uint32_t bench_change;
static bool bench_running;

static bool bench_match(const wchar_t *path) {
    void *f = CreateFileW(path, 0x80000000, 1, NULL, 3, 0, NULL);
    if (f == (void *)-1) return false;
    char token[33];
    unsigned long n = 0;
    bool ok = ReadFile(f, token, sizeof(token), &n, NULL) && n == 32;
    CloseHandle(f);
    for (unsigned i = 0; ok && i < 32; ++i) ok = token[i] == bench_token[i];
    return ok;
}

static bool bench_write(const wchar_t *path, bool add, const void *data, unsigned long n) {
    // FILE_APPEND_DATA / OPEN_ALWAYS for the stream, CREATE_ALWAYS for transitions.
    void *f = CreateFileW(path, add ? 4 : 0x40000000, 1, NULL, add ? 4 : 2, 0, NULL);
    if (f == (void *)-1) return false;
    unsigned long wrote = 0;
    bool ok = (!n || WriteFile(f, data, n, &wrote, NULL)) && wrote == n;
    CloseHandle(f);
    return ok;
}

static void bench_report(const char *text) {
    unsigned n = 0;
    while (n < 256 && text[n]) ++n;
    bench_write(bench_state, false, text, n);
}

static void bench_end(const char *error) {
    if (bench) bench->active = 0;
    if (error) bench_report(error);
    bench_running = false;
    PostQuitMessage(0);
}

static void bench_init(void) {
    wchar_t ini[320], token[34], model[64], expires[16];
    if (!race_ini(ini) || !setting(ini, L"RACE", L"__MAP2LAP_HEADLESS", L"1") ||
        !setting(ini, L"RACE", L"__MAP2LAP_BENCH_MODE", L"auto") ||
        !setting(ini, L"SESSION_0", L"TYPE", L"1") || !setting(ini, L"RACE", L"CARS", L"1") ||
        !setting(ini, L"REMOTE", L"ACTIVE", L"0") || !setting(ini, L"REPLAY", L"ACTIVE", L"0") ||
        !setting(ini, L"RACE", L"TRACK", L"ks_drag") || !setting(ini, L"RACE", L"CONFIG_TRACK", L"drag2000") ||
        GetPrivateProfileStringW(L"RACE", L"MODEL", L"", model, COUNT(model), ini) != 26 ||
        GetPrivateProfileStringW(L"RACE", L"__MAP2LAP_BENCH", L"", token, COUNT(token), ini) != 32 ||
        GetPrivateProfileStringW(L"RACE", L"__MAP2LAP_BENCH_EXPIRES", L"", expires, COUNT(expires), ini) != 10) return;
    model[10] = 0;
    if (!equal(model, L"m2l_bench_")) return;
    uint64_t now, until = 0;
    GetSystemTimeAsFileTime(&now);
    for (int i = 0; i < 10; ++i) {
        if (expires[i] < '0' || expires[i] > '9') return;
        until = until*10 + expires[i]-'0';
    }
    if (now/10000000 > until + 11644473600ULL) return; // Windows epoch to Unix seconds.
    for (int i = 0; i < 32; ++i) {
        wchar_t c = token[i];
        if (!((c >= '0' && c <= '9') || (c >= 'a' && c <= 'f'))) return;
        bench_token[i] = (char)c;
    }
    const wchar_t *armed = L"apps\\lua\\Map2LapBench\\armed";
    if (!bench_match(armed) || !bench_write(armed, false, NULL, 0)) return;
    bench_channel[0] = bench_path[0] = bench_state[0] = bench_cancel[0] = 0;
    append(bench_channel, COUNT(bench_channel), L"Local\\AcTools.CSP.Limited.Map2Lap.Bench.");
    append(bench_channel, COUNT(bench_channel), token);
    append(bench_path, COUNT(bench_path), L"apps\\lua\\Map2LapBench\\");
    append(bench_path, COUNT(bench_path), token);
    append(bench_state, COUNT(bench_state), bench_path);
    append(bench_cancel, COUNT(bench_cancel), bench_path);
    append(bench_path, COUNT(bench_path), L".drive");
    append(bench_state, COUNT(bench_state), L".state");
    append(bench_cancel, COUNT(bench_cancel), L".cancel");
    bench_since = GetTickCount64();
    bench_running = true;
}

static void bench_update(void) {
    if (!bench_running) return;
    if (bench_match(bench_cancel)) return bench_end("cancelled\nTest cancelled.");
    // Allow cold loading, then the 60 s launch and 15 s braking budgets.
    if (GetTickCount64()-bench_since > (bench ? 90000 : 30000))
        return bench_end("failed\nNo response from the AC physics script.");
    if (!bench) {
        bench_mapping = OpenFileMappingW(6, 0, bench_channel);
        if (!bench_mapping) return;
        bench = MapViewOfFile(bench_mapping, 6, 0, 0, sizeof(Bench));
        if (!bench) return bench_end("failed\nCould not open AC telemetry.");
        bench_since = GetTickCount64();
        bench->active = 1;
    }
    // Single writer and reader on x64. Read the terminal flag before taking the
    // producer index so the stop sample always reaches disk before "finishing".
    uint32_t done = bench->done, end = bench->written, change = bench->change;
    while (bench->read < end) {
        uint32_t i = bench->read % 512, count = end - bench->read;
        if (count > 512-i) count = 512-i;
        if (!bench_write(bench_path, true, bench->frames[i], count*sizeof(bench->frames[0])))
            return bench_end("failed\nCould not save AC telemetry.");
        bench->read += count;
    }
    if (change != bench_change || done) {
        bench_report(bench->status);
        bench_change = change;
    }
    if (done) bench_end(NULL);
}

static void bench_close(void) {
    if (bench) UnmapViewOfFile(bench);
    if (bench_mapping) CloseHandle(bench_mapping);
    bench = NULL;
    bench_mapping = NULL;
    bench_running = false;
    bench_change = 0;
}

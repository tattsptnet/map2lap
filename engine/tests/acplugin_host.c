/* Linux test double for the Windows loader. No live process is accessed. */
#include <assert.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <wchar.h>
#define __declspec(x)
#include "../../native/acplugin/plugin.c"

static Bench channel;
static bool quitting, test_bench;
static unsigned long bytes;
uint64_t GetTickCount64(void) { return 100; }
void GetSystemTimeAsFileTime(uint64_t *now) { *now=0; }
void PostQuitMessage(int code) { assert(test_bench && code==0); quitting=true; }
void *OpenFileMappingW(unsigned long access, int inherit, const wchar_t *path) {
    (void)access; (void)inherit; (void)path;
    assert(test_bench);
    return &channel;
}
void *MapViewOfFile(void *f, unsigned long a, unsigned long h, unsigned long l, size_t n) {
    (void)a; (void)h; (void)l;
    assert(f==&channel && n==276+512*43*4);
    return f;
}
int UnmapViewOfFile(const void *p) { assert(p==&channel); return 1; }

static void check_bench(void) {
    test_bench=true;
    bench_running=true;
    bench_update();
    assert(channel.active==1 && !quitting);
    channel.written=514;
    channel.read=511;
    channel.done=1;
    strcpy(channel.status,"finishing");
    bench_update();
    assert(quitting && bytes==3*43*4 && channel.read==514 && !channel.active);
    bench_close();
    test_bench=false;
}

static unsigned char image[0x15e1000];
static const wchar_t *track = L"drau_bruecke_test", *type = L"3";
static const wchar_t *remote = L"0", *replay = L"0";
static bool missing_file, short_read;
int ReadProcessMemory(void *process, const void *src, void *dest, size_t n, size_t *got) {
    (void)process; memcpy(dest,src,n); *got=n; return 1;
}
static void *recovery_caller;
unsigned short RtlCaptureStackBackTrace(unsigned long skip, unsigned long n, void **frames, unsigned long *hash) {
    (void)skip; (void)hash; assert(n > 0); frames[0] = recovery_caller; return 1;
}
static unsigned protects;
static int deny_write, fail_flush;
void *GetModuleHandleW(const wchar_t *name) { (void)name; return image; }
unsigned long GetModuleFileNameW(void *module, wchar_t *out, unsigned long n) {
    (void)module; (void)n; wcscpy(out, L"C:\\AC\\acs.exe"); return wcslen(out);
}
static const char *metadata = "{\"area\":null}";
static const wchar_t *laps = L"1", *race_laps = L"1";

void *CreateFileW(const wchar_t *path, unsigned long access, unsigned long share, void *security,
                  unsigned long disposition, unsigned long flags, void *template) {
    (void)access; (void)share; (void)security; (void)disposition; (void)flags; (void)template;
    if (test_bench) {
        if (access==0x80000000) return (void *)-1;
        return access==4 ? (void *)&bytes : (void *)&channel;
    }
    assert(!wcscmp(path, L"C:\\AC\\content\\tracks\\drau_bruecke_test\\data\\map2lap.json"));
    return missing_file ? (void *)(intptr_t)-1 : (void *)metadata;
}
unsigned long GetFileSize(void *file, unsigned long *high) {
    *high = 0; return (unsigned long)strlen(file);
}
int ReadFile(void *file, void *dest, unsigned long size, unsigned long *got, void *overlap) {
    (void)overlap; memcpy(dest, file, size); *got=short_read ? size - 1 : size; return 1;
}
int WriteFile(void *file, const void *data, unsigned long size, unsigned long *wrote, void *overlap) {
    (void)file; (void)data; (void)size; (void)overlap;
    if (test_bench) {
        if (file==&bytes) bytes+=size;
        else assert(size==9 && !memcmp(data,"finishing",9));
        *wrote=size;
        return 1;
    }
    assert(0 && "The timing fixture has no probe log");
    *wrote = 0;
    return 0;
}
// The A–B finish's stub page: any address works here, the test only reads the bytes.
static unsigned char near_page[4096] __attribute__((aligned(4096)));
static unsigned allocations;
void *VirtualAlloc(void *address, size_t size, unsigned long type, unsigned long protection) {
    (void)address; (void)type; (void)protection;
    assert(size == sizeof(near_page) && !allocations++ && "one page, kept for the process");
    return near_page;
}
int CloseHandle(void *handle) { (void)handle; return 1; }
void *GetProcessHeap(void) { return NULL; }
void *HeapAlloc(void *heap, unsigned long flags, size_t size) { (void)heap; (void)flags; return malloc(size); }
int HeapFree(void *heap, unsigned long flags, void *p) { (void)heap; (void)flags; free(p); return 1; }
long SHGetFolderPathW(void *h, int k, void *v, unsigned long n, wchar_t *out) {
    (void)h; (void)k; (void)v; (void)n; wcscpy(out, L"C:\\Docs"); return 0;
}
unsigned long GetPrivateProfileStringW(const wchar_t *sec, const wchar_t *key, const wchar_t *fallback,
                                        wchar_t *out, unsigned long n, const wchar_t *ini) {
    assert(!wcscmp(ini, L"C:\\Docs\\Assetto Corsa\\cfg\\race.ini"));
    const wchar_t *value = fallback;
    if (laps && !wcscmp(sec,L"SESSION_0") && !wcscmp(key,L"LAPS")) value=laps;
    if (race_laps && !wcscmp(sec,L"RACE") && !wcscmp(key,L"RACE_LAPS")) value=race_laps;
    assert(wcscmp(sec, L"MAP2LAP"));  // A launcher-specific section is irrelevant.
    if (!wcscmp(sec,L"RACE") && !wcscmp(key,L"TRACK")) value=track;
    if (!wcscmp(sec,L"SESSION_0") && !wcscmp(key,L"TYPE")) value=type;
    if (!wcscmp(sec,L"REMOTE") && !wcscmp(key,L"ACTIVE")) value=remote;
    if (!wcscmp(sec,L"REPLAY") && !wcscmp(key,L"ACTIVE")) value=replay;
    wcsncpy(out,value,n-1); out[n-1]=0; return wcslen(out);
}
int VirtualProtect(void *p, size_t n, unsigned long mode, unsigned long *old) {
    (void)p; (void)n; (void)mode; ++protects; *old=0x20; return !deny_write;
}
int FlushInstructionCache(void *p,const void *b,size_t n) {
    (void)p; (void)b; (void)n; if (fail_flush) { fail_flush=0; return 0; } return 1;
}
void *GetCurrentProcess(void) { return NULL; }

static void check_recovery_selection(void) {
    static unsigned char avatar[0x1200], car[0x3300];
    SpawnName spawn = {{'P','I','T'}, 3, 7};
    rollover_base = image;
    recovery_caller = image + RECOVER_CALL + 5;
    avatar[0xdec] = 1;
    assert(!recover_opponent(avatar, NULL, &spawn));
    assert(!recover_opponent(avatar, car, &spawn));  // Player, including the automatic driver.
    car[0x3238] = 5;
    avatar[0xdec] = 0;
    assert(!recover_opponent(avatar, car, &spawn));
    avatar[0xdec] = 1;
    assert(recover_opponent(avatar, car, &spawn));
    recovery_caller = image + RECOVER_CALL;
    assert(!recover_opponent(avatar, car, &spawn));  // Other PIT, e.g. a finisher.
    recovery_caller = image + RECOVER_CALL + 5;
    spawn.chars[0] = 'X';
    assert(!recover_opponent(avatar, car, &spawn));
    rollover_base = NULL;
}

/* The A–B finish's decision: a driver whose car is in a race (session type 3) it has not
   finished sees a straight where the radius window reaches the end of an open line (reach >= 1). */
static void check_open_finish_decision(void) {
    static unsigned char driver[0x400], car[0x400], engine[0x200];
    *(unsigned char **)(driver + 0x1a8) = car;
    *(unsigned char **)(car + 0x138) = engine;
    *(int32_t *)(engine + 0x170) = 3;
    *(int32_t *)(engine + 0x188) = 1;
    *(uint32_t *)(car + 0x204) = 0;
    assert(through_end(driver, 1.f, false));
    assert(through_end(driver, 1.0001f, false));
    assert(!through_end(driver, 0.9999f, false));  // before the end: the game's radius
    assert(!through_end(driver, 1.f, true));       // a closed line has no end
    *(uint32_t *)(car + 0x204) = 1;
    assert(!through_end(driver, 1.f, false));      // finished: the game's stop at the end
    *(uint32_t *)(car + 0x204) = 0;
    *(int32_t *)(engine + 0x170) = 1;
    assert(!through_end(driver, 1.f, false));      // practice
    *(int32_t *)(engine + 0x170) = 3;
    *(int32_t *)(engine + 0x188) = 0;
    assert(!through_end(driver, 1.f, false));      // a race of no laps
}

static void inactive(void) {
    wchar_t name[256];
    assert(acpGetName(name) && wcsstr(name,L"green=off"));
    assert(acpInit(NULL) && acpGetName(name) && wcsstr(name,L"green=off"));
    assert(acpShutdown() && !protects);
}
int main(int argc, char **argv) {
    check_bench();
    check_recovery_selection();
    check_open_finish_decision();
    wchar_t pending[80];
    assert(acpGetName(pending) && wcsstr(pending, L"green=pending"));
    assert(wcsstr(pending, L"rollover=pending"));
    metadata="{\"kind\":\"circuit\"}"; inactive();
    assert(acpGetName(pending) && wcsstr(pending, L"rollover=pending"));
    assert(wcsstr(pending, L"ab=off: track"));  // a circuit's line is closed
    metadata="{\"kind\":\"area\"}"; inactive();
    assert(acpGetName(pending) && wcsstr(pending, L"rollover=off: track"));
    metadata="{\"area\":[1,2,3,4]}"; inactive();
    metadata="{\"k\\u0069nd\":\"circuit\"}"; inactive();
    metadata="{\"area\":null,\"area\":[1]}"; inactive();
    metadata="{\"area\":null} trailing"; inactive();
    metadata="{\"broken\": [1,]}"; inactive();
    metadata="{\"area\":null,\"nested\":{\"kind\":\"circuit\"},\"title\":\"area\",\"kind\":\"route\"}";
    laps=L"2"; race_laps=L"2"; inactive(); race_laps=L"1"; inactive();
    laps=NULL; race_laps=NULL; inactive();
    laps=L"1"; assert(acpGetName(pending) && wcsstr(pending,L"green=pending"));
    laps=NULL; race_laps=L"1"; assert(acpGetName(pending) && wcsstr(pending,L"green=pending"));
    laps=L"1";
    type=L"4"; inactive();
    assert(acpGetName(pending) && wcsstr(pending,L"rollover=off: session"));
    type=L"1"; inactive();
    assert(acpGetName(pending) && wcsstr(pending,L"rollover=off: session"));
    type=L"3";
    // Online the green clock times a Map2Lap route as offline; the AI features stay offline-only.
    remote=L"1";
    assert(acpGetName(pending) && wcsstr(pending,L"green=pending"));
    assert(wcsstr(pending,L"rollover=off: remote") && wcsstr(pending,L"spacing=off: remote"));
    assert(wcsstr(pending,L"ab=off: remote"));
    missing_file=true; inactive(); missing_file=false;  // other tracks stay stock online too
    laps=race_laps=L"2"; inactive(); laps=race_laps=L"1";
    remote=L""; assert(acpGetName(pending) && wcsstr(pending,L"rollover=off: remote"));
    remote=L"0";
    replay=L"1"; inactive();
    assert(acpGetName(pending) && wcsstr(pending,L"rollover=off: replay"));
    replay=L"0";
    track=L"..\\outside"; inactive(); track=L"drau_bruecke_test";
    missing_file=true; inactive();
    assert(acpGetName(pending) && wcsstr(pending,L"rollover=off: track"));
    missing_file=false; short_read=true; inactive();
    assert(acpGetName(pending) && wcsstr(pending,L"rollover=off: track"));
    short_read=false;
    assert(argc==1 || argc==2);
    if (argc==1) return 0;
    FILE *f=fopen(argv[1],"rb");
    assert(f && fread(image,1,sizeof(image),f)==sizeof(image)); fclose(f);
    unsigned char original[0x1dc], expected[sizeof(original)];
    memcpy(original,image+0x2911f0,sizeof(original));
    memcpy(expected,original,sizeof(original));
    wchar_t name[256];
    image[0x1419f20]^=1; assert(acpInit(NULL)); assert(!protects); acpShutdown(); image[0x1419f20]^=1;
    image[0x29138f]^=1; assert(acpInit(NULL) && acpGetName(name));
    assert(wcsstr(name,L"green=off") && wcsstr(name,L"rollover=active"));
    acpShutdown(); image[0x29138f]^=1;
    const size_t rollover_sites[] = {SPAWN_MOVE, RECOVER_CALL, AI_RETIRE};
    for (size_t i = 0; i < COUNT(rollover_sites); ++i) {
        image[rollover_sites[i]] ^= 1;
        assert(acpInit(NULL) && acpGetName(name));
        assert(wcsstr(name,L"green=active") && wcsstr(name,L"rollover=off"));
        assert(acpShutdown());
        image[rollover_sites[i]] ^= 1;
    }
    // The A–B finish: the radius call of the look-ahead braking goes to the stub, and back.
    unsigned char call[5]; memcpy(call,image+LA_RADIUS_CALL,sizeof(call));
    assert(acpInit(NULL) && acpGetName(name) && wcsstr(name,L"ab=active"));
    assert(image[LA_RADIUS_CALL]==0xe8);
    int32_t to; memcpy(&to,image+LA_RADIUS_CALL+1,4);
    unsigned char *stub=image+LA_RADIUS_CALL+5+to;
    assert(stub==near_page);
    static const unsigned char frame[]={0x48,0x83,0xec,0x38, 0x48,0x8b,0x44,0x24,0x60, 0x48,0x89,0x44,0x24,0x20,
                                        0x48,0x89,0x5c,0x24,0x28, 0x48,0xb8};
    assert(!memcmp(stub,frame,sizeof(frame)));
    void *handler; memcpy(&handler,stub+sizeof(frame),8);
    assert(handler==(void *)end_radius);
    static const unsigned char back[]={0xff,0xd0, 0x48,0x83,0xc4,0x38, 0xc3};
    assert(!memcmp(stub+sizeof(frame)+8,back,sizeof(back)));
    assert(acpShutdown() && !memcmp(call,image+LA_RADIUS_CALL,sizeof(call)));
    image[LA_RADIUS_CALL+1]^=1;
    assert(acpInit(NULL) && acpGetName(name) && wcsstr(name,L"ab=off"));
    assert(acpShutdown()); image[LA_RADIUS_CALL+1]^=1;
    unsigned char spawn[39]; memcpy(spawn,image+0xd3b34,sizeof(spawn));
    metadata="{\"kind\":\"circuit\"}"; laps=race_laps=L"2";
    assert(acpInit(NULL) && acpGetName(name));
    assert(wcsstr(name,L"green=off: laps") && wcsstr(name,L"rollover=active"));
    assert(memcmp(spawn,image+0xd3b34,sizeof(spawn)));
    assert(acpShutdown() && !memcmp(spawn,image+0xd3b34,sizeof(spawn)));
    fail_flush=1;  // Circuit: only rollover attempts a write.
    assert(acpInit(NULL) && acpGetName(name) && wcsstr(name,L"rollover=off"));
    assert(!memcmp(spawn,image+SPAWN_MOVE,sizeof(spawn)) && acpShutdown());
    laps=race_laps=L"1"; metadata="{}";
    deny_write=1; assert(acpInit(NULL)); assert(!memcmp(original,image+0x2911f0,sizeof(original)));
    assert(acpGetName(name) && wcsstr(name,L"failed")); acpShutdown(); deny_write=0;
    fail_flush=1; assert(acpInit(NULL)); assert(!memcmp(original,image+0x2911f0,sizeof(original)));
    assert(acpGetName(name) && wcsstr(name,L"failed")); acpShutdown();
    assert(acpInit(NULL) && acpGetName(name) && wcsstr(name,L"green=active"));
    memcpy(expected+0x29138f-0x2911f0,green_clock,sizeof(green_clock));
    assert(!memcmp(expected,image+0x2911f0,sizeof(expected)));
    assert(acpShutdown() && !memcmp(original,image+0x2911f0,sizeof(original)));
    puts("Gates, image and code mismatch, write failure, independent clock and rollover states, rollback and shutdown passed.");
}

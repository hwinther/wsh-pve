/*
 * SGINST.EXE: installs SoftGPU's display driver (VMDisp9x for QEMU's standard VGA) and WineD3D in a
 * Windows 98 guest of a qemu-3dfx QEMU without any dialogue, from the media it runs from: what
 * Device Manager's "Have Disk" with the media's VMDISP9X.INF and SoftGPU's own installer do for its
 * QEMU-3dfx profile, for a script or a test that can't click through them.
 *
 *   SGINST [/Q] [/MODE:<bpp>,<width>,<height>] [/D:<dir>]
 *
 *   /Q      no message box at the end (the result is in the exit status and the log)
 *   /MODE:  the desktop's mode after the restart (default: the INF's, 8,640,480)
 *   /D:     copy qmfxgl32.dll and fxmemmap.vxd from this directory (the qemu-3dfx-drivers release
 *           of the host's revision) into C:\WINDOWS\SYSTEM first; without it they must be there
 *
 * It works through INSTALL.TXT next to it (build.sh writes it from VMDISP9X.INF's [Qemu] section,
 * the lines SoftGPU enables for this profile included): the files to copy into the system
 * directory and the registry changes, where HKR is the class key of the std VGA (PCI
 * VEN_1234&DEV_1111) device, which it finds under HKLM\Enum\PCI. Then the device's class key gets
 * the INF's name and section, as Device Manager would leave it. Windows must be restarted after it.
 *
 * Log: C:\WINDOWS\SGINST.LOG. Exit status 0 when installed, 1 when something failed (see the log).
 * No C runtime: KERNEL32, USER32 and ADVAPI32 only. Copyright 2026 WsHosting ENK, GPL-3.
 */
#include <windows.h>
#include <stdarg.h>
#include <stdint.h>

void *memset(void *d, int c, size_t n)
{
	unsigned char *p = d;
	while (n--)
		*p++ = (unsigned char)c;
	return d;
}

void *memcpy(void *d, const void *s, size_t n)
{
	unsigned char *a = d;
	const unsigned char *b = s;
	while (n--)
		*a++ = *b++;
	return d;
}

static char media[MAX_PATH], sysdir[MAX_PATH], windir[MAX_PATH], hkr[MAX_PATH];
static HANDLE logf = INVALID_HANDLE_VALUE;
static int quiet, errors;
static char list[65536];

static void say(const char *fmt, ...)
{
	char line[1024];
	va_list ap;
	va_start(ap, fmt);
	int n = wvsprintfA(line, fmt, ap);
	va_end(ap);
	line[n++] = '\r';
	line[n++] = '\n';
	DWORD w;
	if (logf != INVALID_HANDLE_VALUE)
		WriteFile(logf, line, (DWORD)n, &w, NULL);
}

static void fail(const char *fmt, const char *a, long b)
{
	char msg[512];
	wsprintfA(msg, fmt, a, b);
	say("ERROR %s", msg);
	errors++;
}

/* The next field of a tab-separated line; NULL at the end */
static char *field(char **s)
{
	if (!*s)
		return NULL;
	char *f = *s;
	while (**s && **s != '\t')
		(*s)++;
	if (**s)
		*(*s)++ = 0;
	else
		*s = NULL;
	return f;
}

static int istarts(const char *s, const char *prefix)
{
	while (*prefix) {
		char a = *s++, b = *prefix++;
		if (a >= 'a' && a <= 'z')
			a -= 32;
		if (b >= 'a' && b <= 'z')
			b -= 32;
		if (a != b)
			return 0;
	}
	return 1;
}

static long to_long(const char *s)
{
	long v = 0;
	int base = 10;
	if (s[0] == '0' && (s[1] == 'x' || s[1] == 'X')) {
		base = 16;
		s += 2;
	}
	for (;; s++) {
		int d;
		if (*s >= '0' && *s <= '9')
			d = *s - '0';
		else if (base == 16 && *s >= 'a' && *s <= 'f')
			d = *s - 'a' + 10;
		else if (base == 16 && *s >= 'A' && *s <= 'F')
			d = *s - 'A' + 10;
		else
			return v;
		v = v * base + d;
	}
}

/* The class key of the std VGA: HKLM\Enum\PCI\VEN_1234&DEV_1111...\<instance>, value Driver */
static int find_class_key(char *enum_key, size_t n)
{
	HKEY pci;
	if (RegOpenKeyExA(HKEY_LOCAL_MACHINE, "Enum\\PCI", 0, KEY_READ, &pci) != ERROR_SUCCESS)
		return 0;
	char dev[256], inst[256], drv[128];
	int found = 0;
	for (DWORD i = 0; !found && RegEnumKeyA(pci, i, dev, sizeof(dev)) == ERROR_SUCCESS; i++) {
		if (!istarts(dev, "VEN_1234&DEV_1111"))
			continue;
		HKEY d;
		if (RegOpenKeyExA(pci, dev, 0, KEY_READ, &d) != ERROR_SUCCESS)
			continue;
		for (DWORD j = 0; RegEnumKeyA(d, j, inst, sizeof(inst)) == ERROR_SUCCESS; j++) {
			HKEY k;
			if (RegOpenKeyExA(d, inst, 0, KEY_READ, &k) != ERROR_SUCCESS)
				continue;
			DWORD type, sz = sizeof(drv);
			if (RegQueryValueExA(k, "Driver", NULL, &type, (BYTE *)drv, &sz) == ERROR_SUCCESS && type == REG_SZ &&
			    istarts(drv, "DISPLAY\\")) {
				wsprintfA(hkr, "System\\CurrentControlSet\\Services\\Class\\%s", drv);
				if ((size_t)lstrlenA(dev) + lstrlenA(inst) + 12 < n)
					wsprintfA(enum_key, "Enum\\PCI\\%s\\%s", dev, inst);
				found = 1;
			}
			RegCloseKey(k);
			if (found)
				break;
		}
		RegCloseKey(d);
	}
	RegCloseKey(pci);
	return found;
}

/* root and subkey of a line ("HKR" or "HKLM"), joined into an HKLM path */
static int key_path(const char *root, const char *sub, char *out)
{
	if (!lstrcmpiA(root, "HKR")) {
		if (*sub)
			wsprintfA(out, "%s\\%s", hkr, sub);
		else
			lstrcpyA(out, hkr);
		return 1;
	}
	if (!lstrcmpiA(root, "HKLM")) {
		lstrcpyA(out, sub);
		return 1;
	}
	return 0;
}

/* RegDeleteKey of Windows 9x deletes a key with its subkeys */
static void reg_delete_key(const char *path)
{
	LONG r = RegDeleteKeyA(HKEY_LOCAL_MACHINE, path);
	say("delete key HKLM\\%s: %s", path, r == ERROR_SUCCESS ? "deleted" : "not there");
}

static void reg_delete_value(const char *path, const char *name)
{
	HKEY k;
	if (RegOpenKeyExA(HKEY_LOCAL_MACHINE, path, 0, KEY_ALL_ACCESS, &k) != ERROR_SUCCESS)
		return;
	LONG r = RegDeleteValueA(k, name);
	RegCloseKey(k);
	say("delete HKLM\\%s %s: %s", path, name, r == ERROR_SUCCESS ? "deleted" : "not there");
}

/* An AddReg line: flags as in an INF (0 string, 0x00010001 DWORD, bit 1 no-clobber) */
static void reg_set(const char *path, const char *name, long flags, const char *value)
{
	HKEY k;
	DWORD disp;
	if (RegCreateKeyExA(HKEY_LOCAL_MACHINE, path, 0, NULL, 0, KEY_ALL_ACCESS, NULL, &k, &disp) != ERROR_SUCCESS) {
		fail("can't create HKLM\\%s (%ld)", path, 0);
		return;
	}
	if (!name || (!*name && !value)) {
		/* A line with the key only: Windows' own INF installer gives the key an empty default
		 * value, and Windows looks for one. The display's MODES\<bpp>\<x>,<y> keys are such lines:
		 * without the value Windows finds no such mode and starts VGA.DRV instead of the driver. */
		LONG r = RegSetValueExA(k, "", 0, REG_SZ, (const BYTE *)"", 1);
		if (r != ERROR_SUCCESS)
			fail("can't set the default value of HKLM\\%s (%ld)", path, r);
		RegCloseKey(k);
		return;
	}
	if ((flags & 2) && RegQueryValueExA(k, name, NULL, NULL, NULL, NULL) == ERROR_SUCCESS) {
		say("keep HKLM\\%s %s (no-clobber)", path, name);
		RegCloseKey(k);
		return;
	}
	LONG r;
	if ((flags & 0xFFFF0001L) == 0x00010001L) {
		DWORD v = (DWORD)to_long(value ? value : "0");
		r = RegSetValueExA(k, name, 0, REG_DWORD, (const BYTE *)&v, sizeof(v));
		say("set HKLM\\%s %s = dword %lu", path, name, (unsigned long)v);
	} else {
		const char *v = value ? value : "";
		r = RegSetValueExA(k, name, 0, REG_SZ, (const BYTE *)v, (DWORD)lstrlenA(v) + 1);
		say("set HKLM\\%s %s = \"%s\"", path, *name ? name : "(default)", v);
	}
	if (r != ERROR_SUCCESS)
		fail("can't set a value in HKLM\\%s (%ld)", path, r);
	RegCloseKey(k);
}

static void copy_to_system(const char *from_dir, const char *file)
{
	char src[MAX_PATH], dst[MAX_PATH];
	wsprintfA(src, "%s\\%s", from_dir, file);
	wsprintfA(dst, "%s\\%s", sysdir, file);
	SetFileAttributesA(dst, FILE_ATTRIBUTE_NORMAL);
	if (CopyFileA(src, dst, FALSE)) {
		SetFileAttributesA(dst, FILE_ATTRIBUTE_NORMAL); /* from a CD it comes read-only */
		say("copied %s to %s", src, dst);
		return;
	}
	DWORD e = GetLastError();
	if (e != ERROR_SHARING_VIOLATION && e != ERROR_ACCESS_DENIED) {
		fail("can't copy %s (error %ld)", src, (long)e);
		return;
	}
	/* In use (an earlier VMDisp9x is the running display driver): next to it under another name, and
	 * WININIT.INI's [rename] puts it in place at the next start, before Windows loads it, as Windows'
	 * own setup does */
	char tmp[MAX_PATH];
	lstrcpyA(tmp, dst);
	for (int i = lstrlenA(tmp) - 1; i > 0 && tmp[i] != '\\'; i--)
		if (tmp[i] == '.') {
			tmp[i] = 0;
			break;
		}
	lstrcatA(tmp, ".SG_");
	SetFileAttributesA(tmp, FILE_ATTRIBUTE_NORMAL);
	if (!CopyFileA(src, tmp, FALSE)) {
		fail("can't copy %s (error %ld)", src, (long)GetLastError());
		return;
	}
	SetFileAttributesA(tmp, FILE_ATTRIBUTE_NORMAL);
	char ini[MAX_PATH];
	wsprintfA(ini, "%s\\WININIT.INI", windir);
	if (!WritePrivateProfileStringA("rename", dst, tmp, ini)) {
		fail("can't write WININIT.INI for %s (error %ld)", dst, (long)GetLastError());
		return;
	}
	say("%s is in use: copied to %s, replaced at the next start (WININIT.INI)", dst, tmp);
}

static int exists(const char *path)
{
	return GetFileAttributesA(path) != 0xFFFFFFFF;
}

static void run_list(void)
{
	char path[MAX_PATH];
	wsprintfA(path, "%s\\INSTALL.TXT", media);
	HANDLE f = CreateFileA(path, GENERIC_READ, FILE_SHARE_READ, NULL, OPEN_EXISTING, 0, NULL);
	DWORD n = 0;
	if (f == INVALID_HANDLE_VALUE || !ReadFile(f, list, sizeof(list) - 1, &n, NULL)) {
		fail("can't read %s (%ld)", path, (long)GetLastError());
		if (f != INVALID_HANDLE_VALUE)
			CloseHandle(f);
		return;
	}
	CloseHandle(f);
	list[n] = 0;
	char *s = list;
	while (*s) {
		char *line = s;
		while (*s && *s != '\r' && *s != '\n')
			s++;
		while (*s == '\r' || *s == '\n')
			*s++ = 0;
		if (!*line || *line == ';')
			continue;
		char *rest = line;
		char *op = field(&rest);
		if (!lstrcmpA(op, "COPY")) {
			copy_to_system(media, field(&rest));
			continue;
		}
		char *root = field(&rest), *sub = field(&rest), *name = field(&rest);
		char key[MAX_PATH * 2];
		if (!root || !sub || !key_path(root, sub, key)) {
			fail("INSTALL.TXT: bad line '%s' (%ld)", op, 0);
			continue;
		}
		if (!lstrcmpA(op, "DELKEY")) {
			reg_delete_key(key);
		} else if (!lstrcmpA(op, "DELVAL")) {
			reg_delete_value(key, name ? name : "");
		} else if (!lstrcmpA(op, "SET")) {
			char *flags = field(&rest), *value = field(&rest);
			reg_set(key, name, flags && *flags ? to_long(flags) : 0, value);
		} else {
			fail("INSTALL.TXT: unknown operation '%s' (%ld)", op, 0);
		}
	}
}

/* The arguments after the program's name */
static const char *args(void)
{
	const char *c = GetCommandLineA();
	if (*c == '"') {
		c++;
		while (*c && *c != '"')
			c++;
		if (*c)
			c++;
	} else {
		while (*c && *c != ' ')
			c++;
	}
	while (*c == ' ')
		c++;
	return c;
}

void WinMainCRTStartup(void)
{
	char mode[32] = "", drivers[MAX_PATH] = "", enum_key[MAX_PATH] = "", path[MAX_PATH];
	GetSystemDirectoryA(sysdir, sizeof(sysdir));
	GetWindowsDirectoryA(windir, sizeof(windir));
	GetModuleFileNameA(NULL, media, sizeof(media));
	for (int i = lstrlenA(media); i > 0; i--)
		if (media[i] == '\\') {
			media[i] = 0;
			break;
		}

	/* options */
	char a[512];
	lstrcpynA(a, args(), sizeof(a));
	for (char *p = a; *p;) {
		while (*p == ' ')
			p++;
		char *w = p;
		while (*p && *p != ' ')
			p++;
		if (*p)
			*p++ = 0;
		if (!lstrcmpiA(w, "/Q"))
			quiet = 1;
		else if (istarts(w, "/MODE:"))
			lstrcpynA(mode, w + 6, sizeof(mode));
		else if (istarts(w, "/D:"))
			lstrcpynA(drivers, w + 3, sizeof(drivers));
	}

	wsprintfA(path, "%s\\SGINST.LOG", windir);
	logf = CreateFileA(path, GENERIC_WRITE, FILE_SHARE_READ, NULL, CREATE_ALWAYS, FILE_ATTRIBUTE_NORMAL, NULL);
	say("SGINST: SoftGPU (VMDisp9x, WineD3D) for qemu-3dfx, from %s into %s", media, sysdir);

	if (!find_class_key(enum_key, sizeof(enum_key))) {
		fail("no std VGA (PCI VEN_1234&DEV_1111) with a display driver under HKLM\\Enum\\PCI%s%ld",
		     " (does Windows see the PCI bus? see the guide's SeaBIOS note) ", 0);
	} else {
		say("device HKLM\\%s, class key (HKR) HKLM\\%s", enum_key, hkr);
		if (*drivers) {
			copy_to_system(drivers, "QMFXGL32.DLL");
			copy_to_system(drivers, "FXMEMMAP.VXD");
		}
		static const char *const need[] = {"QMFXGL32.DLL", "FXMEMMAP.VXD"};
		for (int i = 0; i < 2; i++) {
			wsprintfA(path, "%s\\%s", sysdir, need[i]);
			if (!exists(path))
				fail("no %s: copy it from the qemu-3dfx-drivers release of the host's revision (or /D:)%ld",
				     path, 0);
		}
		run_list();
		/* What Device Manager leaves in the class key and the device's key for this INF */
		reg_set(hkr, "DriverDesc", 0, "QEMU STD VGA PCI Adapter");
		reg_set(hkr, "ProviderName", 0, "JHRobotics");
		reg_set(hkr, "InfPath", 0, "VMDISP9X.INF");
		reg_set(hkr, "InfSection", 0, "Qemu");
		reg_set(enum_key, "DeviceDesc", 0, "QEMU STD VGA PCI Adapter");
		reg_set(enum_key, "Mfg", 0, "JHRobotics");
		char src[MAX_PATH], dst[MAX_PATH];
		wsprintfA(src, "%s\\VMDISP9X.INF", media);
		wsprintfA(dst, "%s\\INF\\VMDISP9X.INF", windir);
		if (!CopyFileA(src, dst, FALSE))
			fail("can't copy %s (%ld)", src, (long)GetLastError());
		SetFileAttributesA(dst, FILE_ATTRIBUTE_NORMAL);
		if (*mode) {
			/* the class key's default mode, and the current configuration's (Windows reads that one) */
			char key[MAX_PATH];
			wsprintfA(key, "%s\\DEFAULT", hkr);
			reg_set(key, "Mode", 0, mode);
			char bpp[8] = "", res[24] = "";
			const char *m = mode;
			int i = 0;
			while (*m && *m != ',' && i < 7)
				bpp[i++] = *m++;
			bpp[i] = 0;
			if (*m == ',')
				lstrcpynA(res, m + 1, sizeof(res));
			reg_set("Config\\0001\\Display\\Settings", "BitsPerPixel", 0, bpp);
			reg_set("Config\\0001\\Display\\Settings", "Resolution", 0, res);
		}
	}
	if (errors)
		say("SGINST: %d error(s): not installed completely", errors);
	else
		say("SGINST: done; restart Windows");
	if (logf != INVALID_HANDLE_VALUE)
		CloseHandle(logf);
	if (!quiet)
		MessageBoxA(NULL, errors ? "SoftGPU was not installed completely: see C:\\WINDOWS\\SGINST.LOG."
				: "SoftGPU (VMDisp9x and WineD3D) is installed. Restart Windows.",
			    "SGINST", errors ? MB_ICONSTOP : MB_ICONINFORMATION);
	ExitProcess(errors ? 1 : 0);
}

// Native x64 launcher, compiled with the static MSVC runtime.
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <string>

int WINAPI wWinMain(HINSTANCE, HINSTANCE, PWSTR, int) {
    wchar_t path[32768];
    DWORD n = GetModuleFileNameW(nullptr, path, ARRAYSIZE(path));
    if (!n || n >= ARRAYSIZE(path)) return 1;
    std::wstring dir(path, n);
    dir.resize(dir.find_last_of(L'\\'));
    auto python = dir + L"\\runtime\\pythonw.exe";
    auto script = dir + L"\\app\\ClearFrame.py";
    auto cmd = L"\"" + python + L"\" -E -s -B -X utf8 \"" + script + L"\"";
    STARTUPINFOW startup = { sizeof(startup) };
    PROCESS_INFORMATION child = {};
    if (GetFileAttributesW(script.c_str()) == INVALID_FILE_ATTRIBUTES ||
        !CreateProcessW(python.c_str(), cmd.data(), nullptr, nullptr, FALSE,
                        0, nullptr, dir.c_str(), &startup, &child)) {
        MessageBoxW(nullptr, L"Extract the entire ZIP before running ClearFrame.exe.\n"
            L"请完整解压 ZIP 后再运行 ClearFrame.exe。", L"ClearFrame", MB_ICONERROR);
        return 1;
    }
    CloseHandle(child.hThread);
    CloseHandle(child.hProcess);
    return 0;
}

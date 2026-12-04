using System;
using System.ComponentModel;
using System.Diagnostics;
using System.Globalization;
using System.IO;
using System.Runtime.InteropServices;
using System.Text.RegularExpressions;
using Microsoft.Win32;
using Microsoft.Win32.SafeHandles;

internal static partial class Program
{
    // The Windows registration created by the AppId in Yuzuha.iss.
    const string WindowsUninstallKey = @"Software\Microsoft\Windows\CurrentVersion\Uninstall\{6F551950-F3A9-4D2F-B771-145415993095}_is1";

    internal sealed class UninstallProcess
    {
        internal readonly int Id, SessionId;
        internal readonly string ImagePath;
        internal readonly DateTime StartedUtc;

        internal UninstallProcess(int id, string imagePath, DateTime startedUtc, int sessionId = 0)
        {
            Id = id;
            SessionId = sessionId;
            ImagePath = imagePath;
            StartedUtc = startedUtc;
        }

        internal bool Matches(int id, string imagePath, DateTime startedUtc) =>
            Id == id && Same(ImagePath, imagePath) && StartedUtc == startedUtc;
    }

    internal static bool IsUninstallImageInRoot(string root, string path) =>
        path != null && Regex.IsMatch(path, @"^[A-Za-z]:[\\/]")
        && Same(Path.GetDirectoryName(Full(path)), Path.Combine(root, "uninstall"))
        && Regex.IsMatch(Path.GetFileName(path), @"^unins[0-9]{3}\.exe$", RegexOptions.IgnoreCase | RegexOptions.CultureInvariant);

    internal static UninstallProcess MatchUninstallCaller(
        string registeredImage, UninstallProcess caller, UninstallProcess original, Func<string, string, bool> isSameImage)
    {
        if (Same(caller.ImagePath, registeredImage))
            return caller;
        if (original != null && Same(original.ImagePath, registeredImage)
            && original.StartedUtc <= caller.StartedUtc && isSameImage(caller.ImagePath, original.ImagePath))
            return original;
        return null;
    }

    static bool IsRegisteredUninstaller(string root, string image)
    {
        bool found = false;
        foreach (var hive in new[] { RegistryHive.LocalMachine, RegistryHive.CurrentUser })
        foreach (var view in new[] { RegistryView.Registry64, RegistryView.Registry32 })
        {
            using (var registry = RegistryKey.OpenBaseKey(hive, view))
            using (var key = registry.OpenSubKey(WindowsUninstallKey))
            {
                string location = key?.GetValue("InstallLocation") as string;
                if (string.IsNullOrWhiteSpace(location) || !Path.IsPathRooted(location) || !Same(Full(location), root))
                    continue;

                string command = (key.GetValue("UninstallString") as string)?.Trim();
                if (command == null || (!Same(command, image) && !Same(command, "\"" + image + "\"")))
                    return false;
                found = true;
            }
        }
        return found;
    }

    internal static bool IsInitialUninstallWaiter(UninstallProcess original, UninstallProcess waiting) =>
        waiting != null && waiting.Id != original.Id && Same(waiting.ImagePath, original.ImagePath)
        && waiting.SessionId == original.SessionId && waiting.StartedUtc < original.StartedUtc;

    static UninstallProcess ReadInitialUninstallWaiter(string hexWindow, UninstallProcess original)
    {
        if (hexWindow.Length == 0) return null;
        if (!uint.TryParse(hexWindow, NumberStyles.AllowHexSpecifier, CultureInfo.InvariantCulture, out uint window)
            || window == 0 || GetWindowThreadProcessId(new IntPtr(unchecked((int)window)), out uint id) == 0)
            throw new InvalidOperationException("Cannot verify the window of Inno's pre-elevation uninstall process.");
        var waiting = ReadRunningUninstallProcess((int)id);
        if (!IsInitialUninstallWaiter(original, waiting))
            throw new InvalidOperationException("Inno's pre-elevation process does not match this uninstaller.");
        return waiting;
    }

    static UninstallProcess VerifyCurrentUninstaller(string root, string requestedImage, string hexWindow, out UninstallProcess waiter)
    {
        waiter = null;
        if (!IsUninstallImageInRoot(root, requestedImage))
            throw new InvalidOperationException("The uninstall executable is outside this program's uninstall directory.");
        string image = Full(requestedImage);
        if (!IsRegisteredUninstaller(root, image))
            throw new InvalidOperationException("The uninstall executable does not match the Windows registration for this installation.");
        if ((File.GetAttributes(Path.GetDirectoryName(image)) & FileAttributes.ReparsePoint) != 0
            || (File.GetAttributes(image) & FileAttributes.ReparsePoint) != 0)
            throw new InvalidOperationException("Uninstall through a linked executable or directory is not supported.");

        // Inno copies the original EXE to a temporary second phase, which calls this helper.
        using (var current = Process.GetCurrentProcess())
        {
            var parents = ReadUninstallerParents(current.Id);
            var caller = ReadRunningUninstallProcess(parents.Item1);
            if (caller == null || caller.StartedUtc > current.StartTime.ToUniversalTime())
                throw new InvalidOperationException("Cannot verify the process that invoked uninstall preflight.");
            var original = Same(caller.ImagePath, image) ? null : ReadRunningUninstallProcess(parents.Item2);
            var trusted = MatchUninstallCaller(image, caller, original, (copy, exe) =>
            {
                string digest = FileDigest(exe);
                return digest != null && Same(digest, FileDigest(copy));
            });
            if (trusted == null)
                throw new InvalidOperationException("The registered uninstaller is not the caller or the original of its running Inno copy.");
            // Inno waits on this specific earlier process when it elevated via runas.
            if (hexWindow.Length != 0 && original == null)
                throw new InvalidOperationException("Expected the copied Inno phase for the pre-elevation process.");
            waiter = ReadInitialUninstallWaiter(hexWindow, trusted);
            return trusted;
        }
    }

    static UninstallProcess ReadRunningUninstallProcess(int id)
    {
        if (id <= 0) return null;
        using (var process = Process.GetProcessById(id))
        {
            if (process.HasExited) return null;
            return new UninstallProcess(id, Full(process.MainModule.FileName), process.StartTime.ToUniversalTime(), process.SessionId);
        }
    }

    static Tuple<int, int> ReadUninstallerParents(int processId)
    {
        using (var snapshot = CreateToolhelp32Snapshot(0x00000002, 0))
        {
            if (snapshot.IsInvalid) throw new Win32Exception(Marshal.GetLastWin32Error());
            int caller = ParentProcessId(snapshot, processId);
            return Tuple.Create(caller, caller == 0 ? 0 : ParentProcessId(snapshot, caller));
        }
    }

    static int ParentProcessId(SafeFileHandle snapshot, int processId)
    {
        var entry = new ProcessEntry { Size = (uint)Marshal.SizeOf(typeof(ProcessEntry)) };
        if (!Process32First(snapshot, ref entry)) throw new Win32Exception(Marshal.GetLastWin32Error());
        do
        {
            if (entry.ProcessId == processId) return (int)entry.ParentProcessId;
        } while (Process32Next(snapshot, ref entry));
        return 0;
    }

    [StructLayout(LayoutKind.Sequential, CharSet = CharSet.Unicode)]
    struct ProcessEntry
    {
        internal uint Size, Usage, ProcessId;
        internal UIntPtr DefaultHeapId;
        internal uint ModuleId, Threads, ParentProcessId;
        internal int PriClassBase;
        internal uint Flags;
        [MarshalAs(UnmanagedType.ByValTStr, SizeConst = 260)]
        internal string ExeFile;
    }

    [DllImport("user32.dll", SetLastError = true)]
    static extern uint GetWindowThreadProcessId(IntPtr window, out uint processId);

    [DllImport("kernel32.dll", SetLastError = true)]
    static extern SafeFileHandle CreateToolhelp32Snapshot(uint flags, uint processId);

    [DllImport("kernel32.dll", EntryPoint = "Process32FirstW", ExactSpelling = true, CharSet = CharSet.Unicode, SetLastError = true)]
    static extern bool Process32First(SafeFileHandle snapshot, ref ProcessEntry entry);

    [DllImport("kernel32.dll", EntryPoint = "Process32NextW", ExactSpelling = true, CharSet = CharSet.Unicode, SetLastError = true)]
    static extern bool Process32Next(SafeFileHandle snapshot, ref ProcessEntry entry);
}

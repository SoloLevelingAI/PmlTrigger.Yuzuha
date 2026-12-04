using System;
using System.IO;

internal static partial class SetupTests
{
    static void TestUninstallProcessIdentity(string root)
    {
        var started = new DateTime(2026, 12, 4, 0, 0, 0, DateTimeKind.Utc);
        string directory = Path.Combine(root, "uninstall");
        string cleanImage = Path.Combine(directory, "unins000.exe");
        string upgradedImage = Path.Combine(directory, "unins001.exe");
        string cloneImage = Path.Combine(Path.GetDirectoryName(root), "inno-copy.tmp");
        string outside = Path.Combine(Path.GetDirectoryName(root), "other", "unins001.exe");
        string workbench = Path.Combine(root, "runtime", "desktop", "PmlTwin.Workbench.exe");
        Check(Program.IsUninstallImageInRoot(root, cleanImage), "Clean install's uninstaller is in scope");
        Check(Program.IsUninstallImageInRoot(root, upgradedImage), "Upgraded install's uninstaller is in scope");
        Check(!Program.IsUninstallImageInRoot(root, outside), "Outside same-name executable must not be in scope");
        Check(!Program.IsUninstallImageInRoot(root, workbench), "Running Workbench must not be in scope");
        Check(!Program.IsUninstallImageInRoot(root, Path.Combine(directory, "unins001.exe.backup")), "Lookalike filename");
        Check(!Program.IsUninstallImageInRoot(root, Path.Combine(directory, "nested", "unins001.exe")), "Nested lookalike");

        var clean = new Program.UninstallProcess(20, cleanImage, started);
        var upgraded = new Program.UninstallProcess(30, upgradedImage, started);
        var clone = new Program.UninstallProcess(31, cloneImage, started.AddSeconds(1));
        var fake = new Program.UninstallProcess(40, outside, started.AddSeconds(1));
        var work = new Program.UninstallProcess(50, workbench, started.AddSeconds(1));
        Func<string, string, bool> copied = (from, source) => from == cloneImage && source == upgradedImage;

        Check(Program.MatchUninstallCaller(cleanImage, clean, null, copied) == clean,
            "Direct clean uninstaller identity");
        Check(Program.MatchUninstallCaller(upgradedImage, clone, upgraded, copied) == upgraded,
            "Inno temporary phase exempts only the registered upgraded original");
        Check(Program.MatchUninstallCaller(upgradedImage, clone, clean, copied) == null, "Old unrelated uninstaller");
        Check(Program.MatchUninstallCaller(upgradedImage, fake, null, copied) == null, "Unrelated same-name caller");
        Check(Program.MatchUninstallCaller(upgradedImage, fake, upgraded, copied) == null, "Different bytes under the live parent");
        Check(Program.MatchUninstallCaller(upgradedImage, work, upgraded, copied) == null, "Working desktop cannot stand in for the clone");
        var recycled = new Program.UninstallProcess(30, upgradedImage, started.AddSeconds(2));
        Check(Program.MatchUninstallCaller(upgradedImage, clone, recycled, copied) == null, "Reused parent PID");
        Check(upgraded.Matches(30, upgradedImage, started), "Only the verified live process is exempted");
        Check(!upgraded.Matches(40, upgradedImage, started), "Same registered path with a different PID remains subject to the check");
        Check(!upgraded.Matches(30, outside, started), "Same PID with an outside image remains subject to the check");
        Check(!upgraded.Matches(30, upgradedImage, recycled.StartedUtc), "Reused original PID remains subject to the check");
        var waiter = new Program.UninstallProcess(60, upgradedImage, started.AddSeconds(-1), 0);
        Check(Program.IsInitialUninstallWaiter(upgraded, waiter), "Same registered image and session while waiting for elevation");
        Check(!Program.IsInitialUninstallWaiter(upgraded, new Program.UninstallProcess(60, outside, started.AddSeconds(-1))),
            "An outside same-name window owner must not qualify");
        Check(!Program.IsInitialUninstallWaiter(upgraded, new Program.UninstallProcess(60, upgradedImage, started.AddSeconds(-1), 2)),
            "A window owner in another session must not qualify");
        Check(!Program.IsInitialUninstallWaiter(upgraded, recycled), "An unrelated later copy cannot wait for this elevation");
        Console.WriteLine("PASS: clean and upgraded registered uninstall identity, Inno copy and elevation waiter, wrong parent, wrong PID, same-name and Workbench rejection.");
    }
}

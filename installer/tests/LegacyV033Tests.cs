using System;
using System.Diagnostics;
using System.IO;
using System.Linq;
using System.Reflection;
using System.Runtime.InteropServices;
using System.Text;
using Newtonsoft.Json.Linq;

internal static partial class SetupTests
{
    static void VerifyV033LegacyOwnership(string temp)
    {
        string area = Path.Combine(temp, "legacy-v033");
        string root = Path.Combine(area, "PmlTrigger.Legacy");
        Directory.CreateDirectory(root);
        var old = new JObject { ["files"] = new JArray() };
        var newer = new JObject { ["files"] = new JArray() };
        foreach (string name in new[] { "old-original.dll", "old-edited-before.dll", "old-edited-after.dll",
                "old-replaced.dll", "old-locked.dll", "current.dll", "PMLLIB/pml.index",
                "Knowledge/user.sqlite3", "Marked/UserFile.txt" })
        {
            string path = Path.Combine(root, name);
            Directory.CreateDirectory(Path.GetDirectoryName(path));
            File.WriteAllText(path, "Original public payload fixture.");
            ((JArray)old["files"]).Add(new JObject { ["path"] = name, ["sha256"] = Program.FileDigest(path) });
        }
        ((JArray)newer["files"]).Add(new JObject { ["path"] = "current.dll" });
        File.WriteAllText(Path.Combine(root, "Marked/.yuzuha-user-data.json"), "{}");
        string outside = Path.Combine(area, "Outside");
        Directory.CreateDirectory(outside);
        string external = Path.Combine(outside, "EVARS.INIT");
        File.WriteAllText(external, "Original public payload fixture.");
        File.WriteAllText(Path.Combine(outside, "owned.dll"), "Original public payload fixture.");
        File.WriteAllText(Path.Combine(root, "unknown.ini"), "Unknown config.");
        string junction = Path.Combine(root, "Linked");
        var mkLink = new ProcessStartInfo
        {
            FileName = "cmd.exe",
            Arguments = "/d /c mklink /J \"" + junction + "\" \"" + outside + "\"",
            UseShellExecute = false,
            CreateNoWindow = true,
            RedirectStandardOutput = true,
            RedirectStandardError = true
        };
        bool junctionAvailable;
        using (var process = Process.Start(mkLink))
        {
            process.StandardOutput.ReadToEnd();
            process.StandardError.ReadToEnd();
            process.WaitForExit();
            junctionAvailable = process.ExitCode == 0;
        }
        if (junctionAvailable)
            ((JArray)old["files"]).Add(new JObject { ["path"] = "Linked/owned.dll", ["sha256"] = Program.FileDigest(external) });
        else
            Console.WriteLine("SKIP: Windows refused creation of the isolated junction fixture.");

        File.WriteAllText(Path.Combine(root, "old-edited-before.dll"), "User already edited this.");
        var snapshots = Program.CaptureV033Files(root, old, newer);
        if (junctionAvailable)
            Check(Reason(snapshots, "Linked/owned.dll") == "reparse-point", "Linked file in old manifest was not refused");
        File.WriteAllText(Path.Combine(root, "old-edited-after.dll"), "User edited it after upgrade.");
        string replaced = Path.Combine(root, "old-replaced.dll");
        File.Move(replaced, Path.Combine(outside, "original-detached.dll"));
        File.WriteAllText(replaced, "Original public payload fixture.");
        snapshots.Add(new JObject { ["path"] = "../Outside/EVARS.INIT", ["status"] = "owned", ["identity"] = "untrusted" });
        snapshots.Add(new JObject { ["path"] = "unknown.ini", ["status"] = "owned", ["identity"] = "untrusted" });

        JArray report;
        using (var locked = new FileStream(Path.Combine(root, "old-locked.dll"), FileMode.Open, FileAccess.Read, FileShare.Read))
            report = Program.RemoveV033Files(root, old, newer, snapshots);
        Check(Status(report, "old-original.dll") == "removed" && !File.Exists(Path.Combine(root, "old-original.dll")),
            "Unchanged owned program instance was not removed");
        Check(Reason(report, "old-edited-before.dll") == "modified-at-upgrade" &&
              File.ReadAllText(Path.Combine(root, "old-edited-before.dll")) == "User already edited this.",
            "Edit before upgrade was not preserved");
        Check(Reason(report, "old-edited-after.dll") == "modified-after-upgrade" &&
              File.ReadAllText(Path.Combine(root, "old-edited-after.dll")) == "User edited it after upgrade.",
            "Edit after upgrade was not preserved");
        Check(Reason(report, "old-replaced.dll") == "file-replaced-after-upgrade" && File.Exists(replaced),
            "A same-content replacement must remain");
        Check(Reason(report, "old-locked.dll") == "windows-error-32" && File.Exists(Path.Combine(root, "old-locked.dll")),
            "Locked file must be reported and left in place");
        foreach (string file in new[] { "current.dll", "PMLLIB/pml.index", "Knowledge/user.sqlite3", "Marked/UserFile.txt" })
            Check(File.ReadAllText(Path.Combine(root, file)) == "Original public payload fixture.", "Protected file changed: " + file);
        Check(File.ReadAllText(external) == "Original public payload fixture." &&
              File.ReadAllText(Path.Combine(outside, "owned.dll")) == "Original public payload fixture." &&
              File.ReadAllText(Path.Combine(root, "unknown.ini")) == "Unknown config.", "External or unknown content changed");

        string artifacts = Path.Combine(root, "uninstall");
        Directory.CreateDirectory(artifacts);
        string oldExe = Path.Combine(artifacts, "unins000.exe");
        File.WriteAllText(oldExe, "An inert synthetic generated executable, never invoked.");
        var oldIdentity = Program.ObserveV033Artifact(oldExe, "uninstall/unins000.exe", null, null);
        Check((string)oldIdentity["reason"] == "original-generated-file-not-attested" && File.Exists(oldExe),
            "Unattested generated uninstaller should be held");
        File.WriteAllText(oldExe, "Different bytes in the registered name.");
        var altered = Program.ObserveV033Artifact(oldExe, "uninstall/unins000.exe", null, oldIdentity);
        Check((string)altered["reason"] == "generated-file-changed-after-upgrade" &&
              File.ReadAllText(oldExe) == "Different bytes in the registered name.", "Uninstaller substitution was not recorded");
        string link = Path.Combine(area, "Uninstall Yuzuha.lnk");
        SetOwnedFixtureShortcut(link, oldExe);
        var oldLink = Program.ObserveV033Artifact(link, "synthetic/Uninstall Yuzuha.lnk", oldExe, null);
        Check((string)oldLink["reason"] == "original-generated-file-not-attested", "Unexpected shortcut target read");
        SetOwnedFixtureShortcut(link, external);
        var newLink = Program.ObserveV033Artifact(link, "synthetic/Uninstall Yuzuha.lnk", oldExe, oldLink);
        Check((string)newLink["reason"] == "shortcut-target-changed" && File.Exists(link),
            "A rewritten shortcut target must be identified and retained");
        Check(Program.KnownV033Manifest(Encoding.UTF8.GetBytes(old.ToString())) == null,
            "A lookalike manifest cannot establish public package ownership");

        var repeat = Program.RemoveV033Files(root, old, newer, snapshots);
        Check(Reason(repeat, "old-original.dll") == "missing", "Doubled uninstall should tolerate removed files");
        Check(Status(repeat, "old-locked.dll") == "removed", "An unlocked owned file should remain retryable");
        Console.WriteLine("PASS: exact legacy file cleanup, edits/replacements/locks, unknown and external files, and generated uninstaller/shortcut replacement reporting.");
    }

    static string Reason(JArray rows, string item) =>
        (string)rows.OfType<JObject>().Single(row => (string)row["path"] == item)["reason"];

    static string Status(JArray rows, string item) =>
        (string)rows.OfType<JObject>().Single(row => (string)row["path"] == item)["status"];

    static void SetOwnedFixtureShortcut(string path, string target)
    {
        Type type = Type.GetTypeFromProgID("WScript.Shell", true);
        object shell = Activator.CreateInstance(type);
        object link = null;
        try
        {
            link = type.InvokeMember("CreateShortcut", BindingFlags.InvokeMethod, null, shell, new object[] { path });
            Type linkType = link.GetType();
            linkType.InvokeMember("TargetPath", BindingFlags.SetProperty, null, link, new object[] { target });
            linkType.InvokeMember("Save", BindingFlags.InvokeMethod, null, link, Array.Empty<object>());
        }
        finally
        {
            if (link != null) Marshal.ReleaseComObject(link);
            Marshal.ReleaseComObject(shell);
        }
    }
}

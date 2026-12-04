using System;
using System.Collections.Generic;
using System.ComponentModel;
using System.IO;
using System.Linq;
using System.Runtime.InteropServices;
using System.Runtime.InteropServices.ComTypes;
using System.Security;
using System.Text;
using Microsoft.Win32;
using Newtonsoft.Json;
using Newtonsoft.Json.Linq;

internal static partial class Program
{
    // SHA-256 of the installed manifest shipped by the public v0.3.3 Setup and Agent ZIP.
    const string V033ManifestSha = "5f18f52c1b40e87b013dff07191d1a438c89f992a6bf754a56654de6e5085a20";
    const string V033Ownership = "legacyV033";
    const string V033ManifestName = ".setup-payload.json";

    static byte[] ReadLegacyEvidence(string path, int maxBytes)
    {
        using (var file = new LegacyFile(Absolute(path), false))
            return file.ReadBounded(maxBytes);
    }

    internal static JObject KnownV033Manifest(byte[] bytes)
    {
        if (bytes == null || !Same(Digest(bytes), V033ManifestSha)) return null;
        return ParseLegacyJson(bytes);
    }

    static JObject ParseLegacyJson(byte[] bytes)
    {
        using (var memory = new MemoryStream(bytes, false))
        using (var text = new StreamReader(memory, Utf8, true))
        using (var reader = new JsonTextReader(text))
            return JObject.Load(reader, new JsonLoadSettings { DuplicatePropertyNameHandling = DuplicatePropertyNameHandling.Error });
    }

    static Dictionary<string, string> V033Candidates(JObject old, JObject current)
    {
        var active = new HashSet<string>(((JArray)current["files"]).OfType<JObject>()
            .Select(row => ((string)row["path"]).Replace('\\', '/')), StringComparer.OrdinalIgnoreCase);
        return ((JArray)old["files"]).OfType<JObject>()
            .Where(row => !active.Contains(((string)row["path"]).Replace('\\', '/')))
            .ToDictionary(row => (string)row["path"], row => (string)row["sha256"], StringComparer.OrdinalIgnoreCase);
    }

    internal static JArray CaptureV033Files(string root, JObject old, JObject current)
    {
        var result = new JArray();
        foreach (var item in V033Candidates(old, current))
        {
            try
            {
                // Uses the existing protection for user folders, databases, generated indices and marked directories.
                using (var file = new LegacyFile(ProtectUserData(root, item.Key), false))
                {
                    if (!Same(file.Sha256(), item.Value))
                        result.Add(LegacyEntry(item.Key, "retained", "modified-at-upgrade"));
                    else
                        result.Add(new JObject { ["path"] = item.Key, ["status"] = "owned", ["identity"] = file.Identity });
                }
            }
            catch (Exception ex) when (LegacyAccessFailure(ex))
            {
                result.Add(LegacyEntry(item.Key, "retained", LegacyAccessReason(ex)));
            }
        }
        return result;
    }

    internal static JArray RemoveV033Files(string root, JObject old, JObject current, JArray snapshots)
    {
        var result = new JArray();
        var remaining = V033Candidates(old, current);
        foreach (var row in snapshots.OfType<JObject>())
        {
            string relative = (string)row["path"];
            if (relative == null || !remaining.TryGetValue(relative, out string expected))
                continue;
            // Resolve the path from the trusted manifest rather than from the upgrade record.
            string path = remaining.Keys.First(key => Same(key, relative));
            remaining.Remove(path);
            if ((string)row["status"] != "owned" || string.IsNullOrEmpty((string)row["identity"]))
            {
                result.Add(LegacyEntry(path, "retained", (string)row["reason"] ?? "not-verified-at-upgrade"));
                continue;
            }

            try
            {
                using (var file = new LegacyFile(ProtectUserData(root, path), true))
                {
                    if (!Same(file.Identity, (string)row["identity"]))
                        result.Add(LegacyEntry(path, "retained", "file-replaced-after-upgrade"));
                    else if (!Same(file.Sha256(), expected))
                        result.Add(LegacyEntry(path, "retained", "modified-after-upgrade"));
                    else
                    {
                        file.MarkForRemoval();
                        result.Add(LegacyEntry(path, "removed", "verified-v0.3.3-package-file"));
                    }
                }
            }
            catch (Exception ex) when (LegacyAccessFailure(ex))
            {
                result.Add(LegacyEntry(path, "retained", LegacyAccessReason(ex)));
            }
        }

        foreach (string path in remaining.Keys)
            result.Add(LegacyEntry(path, "retained", "not-verified-at-upgrade"));
        return result;
    }

    static JObject LegacyEntry(string path, string status, string reason) =>
        new JObject { ["path"] = path, ["status"] = status, ["reason"] = reason };

    static bool LegacyAccessFailure(Exception ex) =>
        ex is Win32Exception || ex is IOException || ex is UnauthorizedAccessException || ex is SecurityException
        || ex is ArgumentException || ex is FormatException || ex is JsonException || ex is COMException
        || ex.GetType() == typeof(Exception); // Existing path validation uses Bad(), which returns Exception.

    static string LegacyAccessReason(Exception ex)
    {
        if (ex is Win32Exception win32)
            return win32.NativeErrorCode == 2 || win32.NativeErrorCode == 3
                ? "missing" : "windows-error-" + win32.NativeErrorCode;
        if (ex is FileNotFoundException || ex is DirectoryNotFoundException) return "missing";
        if (ex is UnauthorizedAccessException || ex is SecurityException) return "access-denied";
        if (ex is COMException) return "shortcut-unreadable";
        if (ex.GetType() == typeof(Exception))
            return ex.Message.Contains("Reparse path refused") ? "reparse-point" : "unsafe-or-user-protected-path";
        return "could-not-verify-file";
    }

    static JObject ReadV033OwnedState(string root)
    {
        string marker = Marker(root);
        if (!File.Exists(marker)) return null;
        var state = ParseLegacyJson(ReadLegacyEvidence(marker, 4 * 1024 * 1024));
        return Same((string)state["owner"], Owner2) && Same((string)state["root"], root) ? state : null;
    }

    static JObject CaptureV033Ownership(string root, JObject current)
    {
        try
        {
            if (!File.Exists(Path.Combine(root, V033ManifestName))) return null;
            var bytes = ReadLegacyEvidence(Path.Combine(root, V033ManifestName), 1024 * 1024);
            var old = KnownV033Manifest(bytes);
            var prior = ReadV033OwnedState(root);
            if (old == null) return prior?[V033Ownership] as JObject;
            var state = new JObject { ["root"] = root, ["sourceVersion"] = "0.3.3" };
            var request = prior?["request"] as JObject;
            if (request == null || !Same((string)request["root"], root)
                || !IsProgramFilesOnly(request) || !string.IsNullOrEmpty((string)request["mcpJson"])
                || !(prior["managed"] is JArray managed) || managed.Count != 0)
            {
                state["reason"] = "old-install-has-integration-or-unverified-state";
                return state;
            }

            using (var registry = RegistryKey.OpenBaseKey(RegistryHive.LocalMachine, RegistryView.Registry64))
            using (var key = registry.OpenSubKey(WindowsUninstallKey))
            {
                string location = (key?.GetValue("InstallLocation") as string)?.TrimEnd('\\');
                string command = (key?.GetValue("UninstallString") as string)?.Trim();
                string image = command?.Trim('"');
                if (!Same(location, root) || !Same(key?.GetValue("DisplayVersion") as string, "0.3.3")
                    || !IsUninstallImageInRoot(root, image))
                {
                    state["reason"] = "old-registration-missing-or-target-changed";
                    return state;
                }
                image = Absolute(image);
                state["manifest"] = Convert.ToBase64String(bytes);
                state["files"] = CaptureV033Files(root, old, current);
                bool defaultGroup = Same(key.GetValue("Inno Setup: Icon Group") as string, "Yuzuha")
                    && !Equals(key.GetValue("Inno Setup: No Icons"), 1);
                string imageRelative = Path.Combine("uninstall", Path.GetFileName(image)).Replace('\\', '/');
                state["image"] = imageRelative;
                state["defaultGroup"] = defaultGroup;
                state["generated"] = ObserveV033Generated(root, imageRelative, defaultGroup, null);
                return state;
            }
        }
        catch (Exception ex) when (LegacyAccessFailure(ex))
        {
            return new JObject { ["root"] = root, ["sourceVersion"] = "0.3.3",
                                 ["reason"] = LegacyAccessReason(ex) };
        }
    }

    static string[] V033ShortcutNames() => new[]
    {
        "Uninstall Yuzuha.lnk", "Yuzuha - Folder.lnk", "Yuzuha - INSTALL.lnk",
        "Yuzuha — Folder.lnk", "Yuzuha — INSTALL.lnk"
    };

    internal static JObject ObserveV033Artifact(string path, string label, string expectedTarget, JObject previous)
    {
        try
        {
            using (var file = new LegacyFile(Absolute(path), false))
            {
                string sha = file.Sha256();
                string reason = expectedTarget != null && !Same(ReadLegacyShortcutTarget(path), expectedTarget)
                    ? "shortcut-target-changed"
                    : "original-generated-file-not-attested";
                if (reason != "shortcut-target-changed" && previous != null
                    && (!Same((string)previous["identity"], file.Identity) || !Same((string)previous["sha256"], sha)))
                    reason = "generated-file-changed-after-upgrade";
                var row = LegacyEntry(label, "retained", reason);
                row["sha256"] = sha;
                row["identity"] = file.Identity;
                return row;
            }
        }
        catch (Exception ex) when (LegacyAccessFailure(ex))
        {
            return LegacyEntry(label, "retained", LegacyAccessReason(ex));
        }
    }

    static JArray ObserveV033Generated(string root, string imageRelative, bool defaultGroup, JArray before)
    {
        var result = new JArray();
        if (string.IsNullOrEmpty(imageRelative) || Path.IsPathRooted(imageRelative)) return result;
        string image = Path.Combine(root, imageRelative);
        if (!IsUninstallImageInRoot(root, image)) return result;
        image = Full(image);
        foreach (string suffix in new[] { ".exe", ".dat", ".msg" })
        {
            string path = Path.ChangeExtension(image, suffix);
            string label = "uninstall/" + Path.GetFileName(path);
            if (File.Exists(path) || suffix != ".msg")
                result.Add(ObserveV033Artifact(path, label, null, V033PreviousArtifact(before, label)));
        }

        string programs = Environment.GetFolderPath(Environment.SpecialFolder.CommonPrograms);
        if (!defaultGroup || string.IsNullOrEmpty(programs))
        {
            result.Add(LegacyEntry("CommonPrograms/Yuzuha", "retained", "old-shortcut-group-not-attested"));
            return result;
        }

        foreach (string name in V033ShortcutNames())
        {
            string path = Path.Combine(programs, "Yuzuha", name);
            string label = "CommonPrograms/Yuzuha/" + name;
            var prior = V033PreviousArtifact(before, label);
            if (!File.Exists(path) && prior == null) continue;
            string target = name.StartsWith("Uninstall ", StringComparison.Ordinal) ? image :
                name.EndsWith("INSTALL.lnk", StringComparison.Ordinal) ? Path.Combine(root, "INSTALL.md") : root;
            result.Add(ObserveV033Artifact(path, label, target, prior));
        }
        return result;
    }

    static JObject V033PreviousArtifact(JArray before, string label) =>
        before?.OfType<JObject>().FirstOrDefault(row => Same((string)row["path"], label));

    static string ReadLegacyShortcutTarget(string path)
    {
        // Load only the link data. Never resolve the target or open/execute it.
        var link = (ILegacyShellLink)new LegacyShellLink();
        try
        {
            ((IPersistFile)link).Load(path, 0);
            var target = new StringBuilder(32768);
            return link.GetPath(target, target.Capacity, IntPtr.Zero, 4) == 0
                ? target.ToString().TrimEnd('\\') : null;
        }
        finally { Marshal.ReleaseComObject(link); }
    }

    [ComImport, Guid("00021401-0000-0000-C000-000000000046")]
    class LegacyShellLink { }

    [ComImport, Guid("000214F9-0000-0000-C000-000000000046"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
    interface ILegacyShellLink
    {
        [PreserveSig] int GetPath([Out, MarshalAs(UnmanagedType.LPWStr)] StringBuilder target, int length, IntPtr find, uint flags);
    }

    static string V033OwnershipFile(string report) => Path.Combine(report, "legacy-v033-ownership.json");

    static void SaveV033UpgradeEvidence(JObject plan, JObject manifest, string report)
    {
        if ((bool?)plan["programFilesOnly"] != true || (string)manifest["scope"] != "program") return;
        var evidence = CaptureV033Ownership((string)plan["root"], manifest);
        File.WriteAllText(Absolute(V033OwnershipFile(report)), evidence?.ToString(Formatting.None) ?? "null", Utf8);
    }

    static void BringV033EvidenceIntoState(JObject state, JObject plan, string report)
    {
        if (!File.Exists(V033OwnershipFile(report))) return;
        var evidence = JToken.Parse(Utf8.GetString(ReadLegacyEvidence(V033OwnershipFile(report), 1024 * 1024))) as JObject;
        if (evidence == null || !Same((string)evidence["root"], (string)plan["root"])) return;
        evidence["currentManifestSha256"] = plan["manifestSha256"];
        state[V033Ownership] = evidence;
    }

    static void WriteV033RemovalReceipt(string root, string packagedManifestSha)
    {
        var evidence = ReadV033OwnedState(root)?[V033Ownership] as JObject;
        if (evidence == null) return;
        string report = Absolute(Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),
            "YuzuhaToolkit", "SetupReports", "uninstall-v033-" + Guid.NewGuid().ToString("N")));
        Directory.CreateDirectory(report);
        using (var receiptStream = new FileStream(Absolute(Path.Combine(report, "result.json")),
            FileMode.CreateNew, FileAccess.Write, FileShare.Read))
        using (var output = new StreamWriter(receiptStream, Utf8))
            WriteV033RemovalReceipt(root, evidence, packagedManifestSha, output);
        Console.WriteLine(Path.Combine(report, "result.json"));
    }

    static void WriteV033RemovalReceipt(string root, JObject evidence, string packagedManifestSha, TextWriter output)
    {
        var receipt = new JObject { ["oldVersion"] = "0.3.3", ["root"] = root,
            ["scope"] = "Exact old program payload paths only; no old uninstall command or external changes." };
        try
        {
            var entries = evidence["files"] as JArray;
            if (!Same((string)evidence["root"], root) || entries == null)
            {
                receipt["reason"] = (string)evidence["reason"] ?? "upgrade-ownership-unverified";
                return;
            }
            var old = KnownV033Manifest(Convert.FromBase64String((string)evidence["manifest"] ?? ""));
            byte[] current = ReadLegacyEvidence(Path.Combine(root, V033ManifestName), 2 * 1024 * 1024);
            // The uninstaller also carries the hash compiled from its staged package.
            if (old == null || !Same(Digest(current), packagedManifestSha)
                || !Same(packagedManifestSha, (string)evidence["currentManifestSha256"]))
            {
                receipt["reason"] = "known-package-manifest-mismatch";
                return;
            }

            var program = ParseLegacyJson(current);
            if (!Same((string)program["scope"], "program"))
            {
                receipt["reason"] = "current-install-is-not-program-only";
                return;
            }

            receipt["generatedArtifacts"] = ObserveV033Generated(root, (string)evidence["image"],
                (bool?)evidence["defaultGroup"] == true, evidence["generated"] as JArray);
            receipt["files"] = RemoveV033Files(root, old, program, entries);
        }
        catch (Exception ex) when (LegacyAccessFailure(ex))
        {
            receipt["reason"] = LegacyAccessReason(ex);
        }
        finally
        {
            output.WriteLine(receipt.ToString(Formatting.Indented));
        }
    }
}

"""Exercise pinned public PmlTwin packages only on this GitHub-hosted test branch."""

import ctypes
import hashlib
import json
import os
import re
import runpy
import shutil
import sqlite3
import stat
import subprocess
import sys
import tempfile
import time
import zipfile
from dataclasses import dataclass, replace
from pathlib import Path, PurePosixPath

REPOSITORY = "SoloLevelingAI/PmlTrigger.Yuzuha"
REF = "refs/heads/codex/qa/windows-lifecycle-20261204-bf31"
APP_ID = "{6F551950-F3A9-4D2F-B771-145415993095}_is1"
OWNER = "Yuzuha.Inno.Plan.v2"
BRIDGE = "setup/Yuzuha.SetupBridge.exe"
MANIFEST = ".setup-payload.json"
MARKER = ".yuzuha-inno.json"
OLD_MANIFEST_SHA = "5f18f52c1b40e87b013dff07191d1a438c89f992a6bf754a56654de6e5085a20"
EDITED_BEFORE = "runtime/net10/e_sqlite3.dll"
EDITED_AFTER = "PMLLIB/Addins/YuzuhaRpc.pmlobj"
PROTECTED_INDEX = "PMLLIB/pml.index"
UNMANAGED = "user-installed-settings.ini"
SILENT = ["/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/NOCLOSEAPPLICATIONS"]


@dataclass(frozen=True)
class Release:
    version: str
    product: str
    bundle_size: int
    bundle_sha: str
    setup_size: int
    setup_sha: str

    @property
    def bundle(self):
        return f"{self.product}-{self.version}-Windows-Agent.zip"

    @property
    def setup(self):
        return f"{self.product}-{self.version}-Windows-Setup.exe"


OLD = Release(
    "0.3.3", "Yuzuha", 10554720,
    "06310ca9b35f0afafd701bd5171895c92f661ac177f21ba2ae9be5029e5c2f3e",
    10712765, "d57ab7e719429cd399d7133b9d6917cbd27157403157de2d51f1e854c33017ab",
)
NEW = Release(
    "0.3.5.6", "Phayton", 146216146,
    "615ead29ec986272243247b69a0e40eec383f75b787f396dac9bf60b222754e9",
    146359610, "310ec7483b6ed3565b8c18f1edb01c55301c2dd3221c259e23936ef1b6ba762f",
)


class Refusal(Exception):
    pass


class CheckFailed(Exception):
    pass


def require(condition, message):
    if not condition:
        raise CheckFailed(message)


def hosted_runner():
    expected = {
        "CI": "true", "GITHUB_ACTIONS": "true", "GITHUB_SERVER_URL": "https://github.com",
        "GITHUB_REPOSITORY": REPOSITORY, "GITHUB_REF": REF, "GITHUB_EVENT_NAME": "push",
        "GITHUB_RUN_ATTEMPT": "1", "RUNNER_OS": "Windows",
        "RUNNER_ENVIRONMENT": "github-hosted", "PMLTWIN_RUNNER_ENVIRONMENT": "github-hosted",
    }
    if (os.name != "nt" or any(os.environ.get(key) != value for key, value in expected.items())
            or not re.fullmatch(r"\d+", os.environ.get("GITHUB_RUN_ID", ""))
            or not re.fullmatch(r"[0-9a-f]{40}", os.environ.get("GITHUB_SHA", ""))
            or not os.environ.get("GITHUB_STEP_SUMMARY")):
        raise Refusal("This test requires the first push run on the designated GitHub-hosted Windows branch.")

    import winreg

    with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"HARDWARE\DESCRIPTION\System\BIOS") as key:
        maker = winreg.QueryValueEx(key, "SystemManufacturer")[0]
        model = winreg.QueryValueEx(key, "SystemProductName")[0]
    if maker != "Microsoft Corporation" or model != "Virtual Machine":
        raise Refusal("Expected the Microsoft hosted virtual machine.")
    if not ctypes.windll.shell32.IsUserAnAdmin():
        raise Refusal("The disposable runner is not already elevated. No elevation will be requested.")

    temp = Path(os.environ["RUNNER_TEMP"]).resolve(strict=True)
    if ctypes.windll.kernel32.GetDriveTypeW(str(temp.anchor)) != 3:
        raise Refusal("RUNNER_TEMP must be on a fixed local volume.")
    return temp


def fs_type(path):
    kind = ctypes.create_unicode_buffer(64)
    ok = ctypes.windll.kernel32.GetVolumeInformationW(str(path.anchor), None, 0, None, None, None, kind, 64)
    require(ok, "Cannot read the fixture volume filesystem.")
    return kind.value


def sha(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def json_file(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def safe_text(value):
    line = value.replace("\x00", "")
    for var in ("RUNNER_TEMP", "RUNNER_WORKSPACE", "USERPROFILE", "LOCALAPPDATA", "SystemRoot", "TEMP"):
        path = os.environ.get(var)
        if path:
            line = re.sub(re.escape(path), f"<{var}>", line, flags=re.I)
            line = re.sub(re.escape(path.replace("\\", "/")), f"<{var}>", line, flags=re.I)
    line = re.sub(r"https?://\S+", "<url>", line, flags=re.I)
    line = re.sub(r"(?i)(?:[A-Z]:[\\/]|\\\\)[^\r\n]*", "<absolute path>", line)
    return line[:280]


def command(exe, args, *, timeout, log=None, full_log=False):
    outcome = subprocess.run(
        [str(exe), *map(str, args)], stdin=subprocess.DEVNULL, capture_output=True,
        timeout=timeout, creationflags=subprocess.CREATE_NO_WINDOW,
    )
    record = {"command": Path(exe).name, "exit": outcome.returncode}
    if outcome.returncode:
        combined = outcome.stdout + b"\n" + outcome.stderr
        lines = combined.decode("utf-8-sig", "replace").splitlines()
        record["diagnostic"] = [safe_text(line) for line in lines if line.strip()][-5:]
    if log and log.is_file():
        data = log.read_text(encoding="utf-8-sig", errors="replace")
        wanted = r"Inno Setup version|Install(ation)? process|Uninstall(ation)? process|exit code|error|fail|aborted"
        lines = data.splitlines()
        if full_log and outcome.returncode:
            record["inno"] = [safe_text(line) for line in lines[-64:]]
        else:
            record["inno"] = [safe_text(line) for line in lines if re.search(wanted, line, re.I)][-16:]
        errors = [safe_text(line) for line in lines if "internal error:" in line.lower()]
        if errors:
            record["internalErrors"] = errors[:12]
    return record


def member_path(name):
    path = PurePosixPath(name)
    require(
        path.as_posix() == name and not path.is_absolute() and ".." not in path.parts
        and "\\" not in name and ":" not in name and not any(p.endswith((" ", ".")) for p in path.parts),
        "Invalid archive member name.",
    )
    return path


def verify_archive(bundle, release, stage=None):
    require(bundle.stat().st_size == release.bundle_size and sha(bundle) == release.bundle_sha,
            f"Agent archive size or SHA-256 mismatch for {release.version}.")
    with zipfile.ZipFile(bundle) as archive:
        entries = [entry.filename for entry in archive.infolist() if not entry.is_dir()]
        require(len(set(name.casefold() for name in entries)) == len(entries), "Ambiguous archive names.")
        sums = {}
        for line in archive.read("BUNDLE-SHA256SUMS.txt").decode("utf-8-sig").splitlines():
            if not line.strip():
                continue
            match = re.fullmatch(r"([a-f0-9]{64})  (.+)", line, re.I)
            require(match is not None, "Invalid package checksum list.")
            digest, name = match.groups()
            member_path(name)
            require(name not in sums and name in entries, "Checksum list references an invalid member.")
            with archive.open(name) as stream:
                require(hashlib.file_digest(stream, "sha256").hexdigest() == digest.lower(),
                        "Packaged file did not match its checksum.")
            sums[name] = digest.lower()

        selected = [name for name in entries if name in (MANIFEST, release.setup)
                    or name.startswith(("setup/", "skill/"))]
        require({MANIFEST, release.setup, BRIDGE} <= set(selected) <= sums.keys(),
                "Missing shipped installer, helper, or checksums.")
        require(sums[release.setup] == release.setup_sha
                and archive.getinfo(release.setup).file_size == release.setup_size,
                "Embedded Setup does not match the pinned standalone EXE.")
        manifest = json.loads(archive.read(MANIFEST).decode("utf-8-sig"))
        require(manifest.get("version") == release.version, "Package manifest version mismatch.")
        if stage is not None:
            stage.mkdir()
            for name in selected:
                path = member_path(name)
                require(not stat.S_ISLNK(archive.getinfo(name).external_attr >> 16),
                        "Archive links are not supported.")
                target = stage.joinpath(*path.parts)
                target.parent.mkdir(parents=True, exist_ok=True)
                with archive.open(name) as source, target.open("xb") as destination:
                    shutil.copyfileobj(source, destination)
        return {
            "version": release.version, "bundle": release.bundle, "bundleBytes": release.bundle_size,
            "bundleSha256": release.bundle_sha, "setup": release.setup, "setupBytes": release.setup_size,
            "setupSha256": release.setup_sha, "checkedArchiveMembers": len(sums),
        }


def fetch_release(work, release, receipt):
    bundle = work / release.bundle
    url = f"https://github.com/{REPOSITORY}/releases/download/v{release.version}/{release.bundle}"
    stage = work / f"Media {release.version}"
    receipt["download"] = command(
        "curl.exe", ["--fail", "--silent", "--show-error", "--location", "--proto", "=https",
                     "--proto-redir", "=https", "--retry", "2", "--retry-max-time", "155",
                     "--max-time", "140", "--output", bundle, url], timeout=175,
    )
    require(receipt["download"]["exit"] == 0, f"Could not download the public {release.version} release.")
    receipt["identity"] = verify_archive(bundle, release, stage)
    return stage


def registrations():
    import winreg

    key = r"Software\Microsoft\Windows\CurrentVersion\Uninstall" + "\\" + APP_ID
    entries = set()
    names = ("DisplayVersion", "InstallLocation", "UninstallString")
    for hive, handle in (("HKLM", winreg.HKEY_LOCAL_MACHINE), ("HKCU", winreg.HKEY_CURRENT_USER)):
        for view in (winreg.KEY_WOW64_32KEY, winreg.KEY_WOW64_64KEY):
            try:
                registration = winreg.OpenKey(handle, key, 0, winreg.KEY_READ | view)
            except FileNotFoundError:
                continue
            with registration:
                entries.add((hive, *(winreg.QueryValueEx(registration, field)[0] for field in names)))
    return entries


def registered_uninstaller(program, version, receipt):
    entries = registrations()
    require(len(entries) == 1, "Missing or ambiguous actual Windows uninstall registration.")
    hive, displayed_version, location, uninstall = entries.pop()
    require(displayed_version == version and Path(location).resolve() == program, "Registered version or root mismatch.")
    match = re.fullmatch(r'\s*(?:"([^"]+\.exe)"|([^"\r\n]+\.exe))\s*', uninstall, re.I)
    require(match is not None, "Registered uninstall string is not a standalone executable.")
    path = Path(match.group(1) or match.group(2))
    require(path.is_absolute(), "Registered uninstall executable must use an absolute path.")
    path = path.resolve(strict=True)
    require(path.is_relative_to(program) and re.fullmatch(r"unins\d+\.exe", path.name, re.I),
            "Registered uninstall executable is outside the verified program directory.")
    receipt["registration"] = {
        "hive": hive, "version": displayed_version, "appId": APP_ID,
        "installRoot": program.name, "executable": path.relative_to(program).as_posix(),
    }
    return path


def plan_install(work, label, program, media, prior, record):
    request = {"root": str(program), "integrationMode": "none", "environments": [], "mcpJson": "", "skillTarget": ""}
    req, plan = (work / f"{label}-{ext}.json" for ext in ("request", "plan"))
    req.write_text(json.dumps(request), encoding="utf-8")
    manifest = media / MANIFEST
    record["preview"] = command(media / BRIDGE, ["plan", req, manifest, media / "skill", plan], timeout=60)
    if record["preview"]["exit"]:
        return None
    spec = json_file(plan)
    require(spec["schema"] == 2 and Path(spec["root"]).resolve() == program and spec["changes"] == [],
            "Preview contains an unexpected root, schema, or external changes.")
    require(spec["manifestSha256"] == sha(manifest) and spec["request"] == request,
            "Preview did not retain the pinned manifest or the program-only request.")
    prior_state = spec["priorState"]
    require((prior_state is not None) == prior, "Preview ownership did not match the requested install phase.")
    if prior:
        require(prior_state["owner"] == OWNER and Path(prior_state["root"]).resolve() == program,
                "Preview did not retain the previous owned installation.")
    require(re.fullmatch(r"[0-9a-f]{32}", spec["id"]), "Unexpected preview ID.")
    record["preview"].update(planSha256=sha(plan), externalChanges=0, existingInstall=prior)
    return plan, spec["id"]


def install(work, label, program, reports, media, release, prepared, record):
    plan, plan_id = prepared
    exe = media / release.setup
    require(sha(exe) == release.setup_sha and sha(plan) == record["preview"]["planSha256"],
            "Setup or approved preview changed before execution.")
    log = work / f"{label}-inno.log"
    record["setup"] = command(
        exe, ["/LANG=english", *SILENT, f"/DIR={program}", f"/PLAN={plan}",
              f"/PLANHASH={record['preview']['planSha256']}", f"/LOG={log}"], timeout=210, log=log,
    )
    result_file = reports / plan_id / "result.json"
    if result_file.is_file():
        result = json_file(result_file)
        record["setup"]["bridgeResult"] = result.get("status")
        if result.get("error"):
            record["setup"]["bridgeError"] = safe_text(result["error"])
    require(record["setup"]["exit"] == 0 and record["setup"].get("bridgeResult") == "success",
            f"{label}: Setup or the installer's result.json did not report success.")
    require(not record["setup"].get("internalErrors"), f"{label}: Inno logged internal errors.")
    marker = json_file(program / MARKER)
    require(marker["owner"] == OWNER and Path(marker["root"]).resolve() == program
            and Path(marker["lastReport"]).resolve() == result_file.parent
            and marker["managed"] == [],
            "Installed ownership, report location, or external change list did not match the preview.")
    require(sha(program / MANIFEST) == sha(media / MANIFEST)
            and json_file(program / MANIFEST)["version"] == release.version,
            "Installed manifest did not match the release.")
    require(sha(program / BRIDGE) == sha(media / BRIDGE), "Installed helper did not match the release.")
    return registered_uninstaller(program, release.version, record)


def seed_external(work):
    fixtures = {
        "Fake AVEVA/E3D/EVARS.INIT": b"\xef\xbb\xbf@echo off\r\nrem synthetic test\r\nset pmlui=existing\r\n",
        "Client settings/mcp.json": b'{"mcpServers":{"SyntheticOther":{"command":"synthetic.exe"}}}\n',
        "User Workspace/Projects/APS/synthetic.project": b"synthetic-project-file\n",
        "User Workspace/preferences.json": b'{"project":"APS","module":"DESIGN","mdb":"ALL"}\n',
        "User Workspace/Knowledge/synthetic.md": b"# Synthetic knowledge\n\nUser-authored sample.\n",
    }
    for name, body in fixtures.items():
        path = work / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(body)
    return {name: sha(work / name) for name in fixtures}


def seed_local_knowledge(work, program, expected):
    knowledge = program / "knowledge"
    knowledge.mkdir(exist_ok=True)
    database, note = knowledge / "user.sqlite3", knowledge / "user-notes.md"
    require(not database.exists() and not note.exists(), "A bundled file overlaps a synthetic user fixture.")
    with sqlite3.connect(database) as db:
        db.execute("CREATE TABLE notes (body TEXT)")
        db.execute("INSERT INTO notes VALUES (?)", ("synthetic-only",))
    note.write_bytes(b"# Local note written after installation\n")
    expected.update({p.relative_to(work).as_posix(): sha(p) for p in (database, note)})
    return database


def check_files(work, expected, database):
    for name, digest in expected.items():
        path = work / name
        require(path.is_file() and sha(path) == digest, f"Missing or changed synthetic user file: {name}")
    if database is not None:
        with sqlite3.connect(f"{database.as_uri()}?mode=ro", uri=True) as db:
            require(db.execute("SELECT body FROM notes").fetchall() == [("synthetic-only",)],
                    "Retained SQLite content is unreadable.")


def uninstall_program(work, program, uninstaller, expected, database, record, *, label="uninstall"):
    record["resolvedFrom"] = "Windows Uninstall registration"
    guard_report = work / f"{label}-preflight.txt"
    record["preflight"] = command(
        program / BRIDGE, ["check-program-remove", program, f"--report={guard_report}"], timeout=60,
    )
    if guard_report.is_file():
        record["preflight"]["message"] = safe_text(guard_report.read_text(encoding="utf-8-sig"))
    require(record["preflight"]["exit"] == 0, "Installed helper refused uninstall preflight.")
    require(uninstaller.with_suffix(".dat").is_file(), "Registered uninstaller has no matching Inno data file.")
    log = work / f"{label}-inno.log"
    record["uninstaller"] = command(
        uninstaller, ["/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART", f"/LOG={log}"],
        timeout=130, log=log, full_log=True,
    )
    if record["uninstaller"]["exit"] == 0:
        # Inno's temporary child can finish deleting the original EXE after it exits.
        deadline = time.monotonic() + 12
        while (registrations() or uninstaller.exists()) and time.monotonic() < deadline:
            time.sleep(0.25)
    record["registrationRemoved"] = not registrations()
    record["trackedProgramFilesRemoved"] = not any(
        path.exists() for path in (uninstaller, program / MANIFEST, program / BRIDGE)
    )
    record["ownershipMarkerRemains"] = (program / MARKER).exists()
    check_files(work, expected, database)
    record["retained"] = len(expected)
    require(record["uninstaller"]["exit"] == 0, "Registered uninstaller returned a failure.")
    require(record["registrationRemoved"], "Windows uninstall registration remains.")
    require(record["trackedProgramFilesRemoved"], "The uninstaller left tracked program files.")


def observe_shortcuts(program):
    # Read only links targeting the verified synthetic installation directory.
    script = r"""
$ErrorActionPreference = 'Stop'
$target = $env:PMLTWIN_QA_SHORTCUT_ROOT
$shell = New-Object -ComObject WScript.Shell
$matches = foreach ($scope in @('Programs', 'CommonPrograms')) {
    $folder = [Environment]::GetFolderPath($scope)
    if (-not $folder -or -not (Test-Path -LiteralPath $folder)) { continue }
    foreach ($file in Get-ChildItem -LiteralPath $folder -Recurse -File -Filter '*.lnk' -ErrorAction SilentlyContinue) {
        $link = $shell.CreateShortcut($file.FullName).TargetPath
        if ($link -and ($link.Equals($target,[StringComparison]::OrdinalIgnoreCase) -or
                        $link.StartsWith($target+'\',[StringComparison]::OrdinalIgnoreCase))) {
            $relative = $file.FullName.Substring($folder.Length).TrimStart('\')
            "$scope/$($relative.Replace('\','/'))"
        }
    }
}
ConvertTo-Json -InputObject @($matches | Where-Object { $_ }) -Compress
"""
    env = dict(os.environ, PMLTWIN_QA_SHORTCUT_ROOT=str(program))
    result = subprocess.run(
        ["pwsh", "-NoLogo", "-NoProfile", "-NonInteractive", "-Command", script], env=env,
        stdin=subprocess.DEVNULL, capture_output=True, text=True, encoding="utf-8", timeout=30,
        creationflags=subprocess.CREATE_NO_WINDOW,
    )
    require(result.returncode == 0, "Could not inspect the installation's Start Menu shortcuts.")
    return sorted(json.loads(result.stdout))


def legacy_shortcut_digests():
    # Read the known group on the disposable VM without COM resolving the shortcut targets.
    script = r"""
$ErrorActionPreference = 'Stop'
$names = @('Uninstall Yuzuha.lnk', 'Yuzuha - Folder.lnk', 'Yuzuha - INSTALL.lnk',
           ('Yuzuha ' + [char]0x2014 + ' Folder.lnk'), ('Yuzuha ' + [char]0x2014 + ' INSTALL.lnk'))
$group = Join-Path ([Environment]::GetFolderPath('CommonPrograms')) 'Yuzuha'
$rows = foreach ($name in $names) {
    $path = Join-Path $group $name
    if (-not (Test-Path -LiteralPath $path -PathType Leaf)) { continue }
    $file = Get-Item -LiteralPath $path
    if ($file.Attributes -band [IO.FileAttributes]::ReparsePoint) { throw 'Unexpected shortcut link' }
    [pscustomobject]@{
        path = "CommonPrograms/Yuzuha/$($file.Name)"
        sha256 = (Get-FileHash -LiteralPath $file.FullName -Algorithm SHA256).Hash.ToLowerInvariant()
    }
}
ConvertTo-Json -InputObject @($rows | Where-Object { $_ }) -Compress
"""
    result = subprocess.run(
        ["pwsh", "-NoLogo", "-NoProfile", "-NonInteractive", "-Command", script],
        stdin=subprocess.DEVNULL, capture_output=True, text=True, encoding="utf-8", timeout=30,
        creationflags=subprocess.CREATE_NO_WINDOW,
    )
    require(result.returncode == 0, "Could not hash the literal legacy Start Menu links.")
    return {item["path"]: item["sha256"] for item in json.loads(result.stdout)}


def old_program_files(old_media, new_media):
    manifest = old_media / MANIFEST
    require(sha(manifest) == OLD_MANIFEST_SHA, "v0.3.3 installed-manifest identity changed.")
    current = {row["path"].casefold() for row in json_file(new_media / MANIFEST)["files"]}
    old_files = {row["path"]: row["sha256"] for row in json_file(manifest)["files"]
                 if row["path"].casefold() not in current}
    require(len(old_files) == 46 and {EDITED_BEFORE, EDITED_AFTER, PROTECTED_INDEX} <= old_files.keys(),
            "Unexpected set of v0.3.3-only program files.")
    for name in old_files:
        member_path(name)
    return old_files


def edit_legacy_fixture(program, name, original, payload):
    file = program / name
    require(file.is_file() and sha(file) == original, f"The old file differs from the package: {name}")
    with file.open("ab") as stream:
        stream.write(payload)
    return sha(file)


def legacy_uninstall_assets(program, old_uninstaller):
    require(old_uninstaller.parent == program / "uninstall", "Unexpected legacy uninstaller location.")
    return {file.relative_to(program).as_posix(): sha(file)
            for file in (old_uninstaller.with_suffix(suffix) for suffix in (".exe", ".dat", ".msg"))
            if file.is_file()}


def verify_legacy_cleanup(program, reports, prior_reports, old_files, protected, result):
    receipts = set(reports.glob("uninstall-v033-*/result.json")) - prior_reports
    require(len(receipts) == 1, "Registered uninstall did not write exactly one legacy-cleanup receipt.")
    document = json_file(receipts.pop())
    require("reason" not in document, "Legacy receipt refused the upgrade attestation: " + str(document.get("reason")))
    require(Path(document["root"]).resolve() == program and document["oldVersion"] == OLD.version,
            "Legacy receipt belongs to a different install.")
    rows = {row["path"]: row for row in document["files"]}
    require(len(rows) == len(document["files"]) and rows.keys() == old_files.keys(),
            "Legacy receipt did not account for the exact v0.3.3-only manifest.")
    retained = {
        EDITED_BEFORE: "modified-at-upgrade",
        EDITED_AFTER: "modified-after-upgrade",
        PROTECTED_INDEX: "unsafe-or-user-protected-path",
    }
    for name, row in rows.items():
        reason = retained.get(name, "verified-v0.3.3-package-file")
        status = "retained" if name in retained else "removed"
        require(row["status"] == status and row["reason"] == reason,
                f"Unexpected registered-uninstall disposition for {name}: {row['status']}/{row['reason']}.")
        if status == "removed":
            require(not (program / name).exists(), f"Old original still present after uninstall: {name}")
    verify_legacy_protected(program, protected)
    result.update(status="passed", removed=len(rows) - len(retained), retained=retained,
                  protectedFilesSha256=protected, pathDispositions=list(rows.values()))

    return {item["path"]: item for item in document["generatedArtifacts"]}


def verify_legacy_protected(program, protected):
    for name, digest in protected.items():
        path = program / name
        require(path.is_file() and sha(path) == digest, f"Missing or altered protected legacy fixture: {name}")


def observe_old_files(program, old_files, uninstallers):
    items = {}
    for name, expected in old_files.items():
        file = program / Path(name)
        items[name] = {"present": file.is_file(), "matchesOld": file.is_file() and sha(file) == expected}
    executables = {}
    for file in uninstallers:
        executables[file.relative_to(program).as_posix()] = {
            "exe": file.is_file(), "dat": file.with_suffix(".dat").is_file(), "msg": file.with_suffix(".msg").is_file(),
        }
    return {"legacyManifestSample": items, "uninstallGenerations": executables, "shortcuts": observe_shortcuts(program)}


def verify_busy_workbench(work, program, uninstaller, media, expected, database, receipt):
    relative = "runtime/desktop/PmlTwin.Workbench.exe"
    entry = next(row for row in json_file(media / MANIFEST)["files"] if row["path"] == relative)
    exe = program / relative
    require(sha(exe) == entry["sha256"], "Installed Workbench does not match the candidate.")
    workspace = work / "Synthetic Workbench"
    workspace.mkdir()
    startup = subprocess.STARTUPINFO()
    startup.dwFlags |= subprocess.STARTF_USESHOWWINDOW
    startup.wShowWindow = subprocess.SW_HIDE
    before = registrations()
    tracked = {file: sha(file) for file in (program / MANIFEST, program / MARKER, uninstaller)}
    process = None
    try:
        process = subprocess.Popen(
            [str(exe), "--workspace", str(workspace)], cwd=exe.parent, stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, startupinfo=startup,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
        # Wait for hosted WPF process startup before observing the actual registered uninstall command.
        time.sleep(2)
        receipt["workbench"] = {"image": relative, "sha256": entry["sha256"], "running": process.poll() is None,
                                "launchArgument": "--workspace (synthetic runner directory)"}
        require(process.poll() is None, "Workbench exited before the live-process check.")
        log = work / "busy-uninstall-inno.log"
        receipt["uninstaller"] = command(
            uninstaller, ["/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART", f"/LOG={log}"],
            timeout=60, log=log, full_log=True,
        )
        refusal = receipt["uninstaller"]
        expected_reason = "close the process using the installation: pmltwin.workbench"
        receipt["busyRefused"] = refusal["exit"] != 0 and any(
            expected_reason in line.lower() for line in refusal.get("inno", [])
        )
        require(receipt["busyRefused"], "The registered uninstaller did not refuse the live Workbench as expected.")
        require(process.poll() is None, "The uninstaller ended the test Workbench process.")
        require(registrations() == before and all(path.is_file() and sha(path) == digest
                                                 for path, digest in tracked.items()),
                "The busy uninstall attempt changed the installation.")
        check_files(work, expected, database)
        receipt["installationAndFixturesUnchanged"] = True
    finally:
        # Own and close only the exact disposable Workbench test process started above.
        if process is not None and process.poll() is None:
            process.terminate()
            process.wait(timeout=15)
            receipt["testProcessStopped"] = True


def run_lifecycle(work, reports, label, source_media, release, media, receipt, *, cleanup=False):
    require(not registrations(), "AppId already registered before the isolated scenario.")
    work.mkdir()
    steps = receipt["steps"] = {}
    cross_version = label == "upgrade"
    expected = seed_external(work)
    program = work / "PmlTrigger Program"
    initial_release, initial_media = (OLD, source_media) if cross_version else (release, media)
    first = steps[f"initial-v{initial_release.version}"] = {}
    prepared = plan_install(work, "initial", program, initial_media, False, first)
    require(prepared is not None, "Clean-install preview failed.")
    check_files(work, expected, None)
    old_uninstaller = install(work, "initial", program, reports, initial_media, initial_release, prepared, first)
    if cross_version:
        old_links = legacy_shortcut_digests()
    check_files(work, expected, None)
    database = seed_local_knowledge(work, program, expected)
    first["retained"] = len(expected)
    first["shortcuts"] = observe_shortcuts(program)
    receipt["fixtureSha256"] = expected
    uninstaller = old_uninstaller

    if cross_version:
        old_files = old_program_files(source_media, media)
        receipt["oldOnlyManifestFiles"] = len(old_files)
        receipt["oldInstallObservation"] = observe_old_files(program, old_files, [old_uninstaller])
        require(all(item["matchesOld"] for item in receipt["oldInstallObservation"]["legacyManifestSample"].values()),
                "Could not establish all v0.3.3-only package files before upgrading.")
        old_artifacts = legacy_uninstall_assets(program, old_uninstaller)
        require({old_uninstaller.relative_to(program).as_posix(),
                 old_uninstaller.with_suffix(".dat").relative_to(program).as_posix()} <= old_artifacts.keys(),
                "The old registered EXE and its associated data are required in this fixture.")
        require(len(old_links) == 3, "Could not establish the original three literal old shortcut files.")
        generated = {**old_artifacts, **old_links}
        protected = {PROTECTED_INDEX: old_files[PROTECTED_INDEX]}
        protected[EDITED_BEFORE] = edit_legacy_fixture(program, EDITED_BEFORE, old_files[EDITED_BEFORE],
                                                      b"\nSynthetic edit before upgrade.\n")
        unmanaged = program / UNMANAGED
        with unmanaged.open("xb") as stream:
            stream.write(b"synthetic-user-input=true\n")
        protected[UNMANAGED] = sha(unmanaged)
        upgrade = steps["upgrade-v0.3.5.6"] = {}
        prepared = plan_install(work, "upgrade", program, media, True, upgrade)
        require(prepared is not None, "New package could not preview the in-place upgrade.")
        check_files(work, expected, database)
        uninstaller = install(work, "upgrade", program, reports, media, release, prepared, upgrade)
        check_files(work, expected, database)
        require(uninstaller != old_uninstaller, "Upgrade did not register a distinct new uninstaller.")
        upgrade["retained"] = len(expected)
        evidence = json_file(program / MARKER)["legacyV033"]
        post_upgrade_links = legacy_shortcut_digests()
        upgrade["legacyGeneratedDiagnostics"] = [
            {key: row[key] for key in ("path", "reason", "sha256") if key in row}
            for row in evidence["generated"]
        ]
        require(evidence["currentManifestSha256"] == sha(media / MANIFEST),
                "The upgrade did not bind the old file record to the tested candidate.")
        captured = {row["path"]: row for row in evidence["files"]}
        require(captured.keys() == old_files.keys() and len(captured) == len(evidence["files"]),
                "The actual upgrade did not record all old-only files.")
        for name, row in captured.items():
            reason = {EDITED_BEFORE: "modified-at-upgrade", PROTECTED_INDEX: "unsafe-or-user-protected-path"}.get(name)
            if reason:
                require(row["status"] == "retained" and row["reason"] == reason,
                        f"Upgrade misclassified a protected legacy file: {name}")
            else:
                require(row["status"] == "owned" and row["identity"], f"Upgrade failed to identify {name}.")
        upgrade["legacyOwnership"] = {"owned": sum(row["status"] == "owned" for row in captured.values()),
                                      "retained": sum(row["status"] == "retained" for row in captured.values())}
        protected[EDITED_AFTER] = edit_legacy_fixture(program, EDITED_AFTER, old_files[EDITED_AFTER],
                                                     b"\nSynthetic edit after upgrade.\n")
        verify_legacy_protected(program, protected)
        generations = list(dict.fromkeys((old_uninstaller, uninstaller)))
        receipt["upgradedObservation"] = observe_old_files(program, old_files, generations)
        try:
            verify_busy_workbench(work, program, uninstaller, media, expected, database,
                                  steps.setdefault("busy-workbench-uninstall", {}))
        except (CheckFailed, OSError, ValueError, KeyError, StopIteration, subprocess.TimeoutExpired) as error:
            receipt["workbenchCheckError"] = safe_text(str(error))
            require(registrations() and uninstaller.is_file(), "Busy check changed the installed registration.")
        require(observe_old_files(program, old_files, generations) == receipt["upgradedObservation"],
                "Busy check changed the observed legacy program files or shortcuts.")
        verify_legacy_protected(program, protected)
        prior_legacy_reports = set(reports.glob("uninstall-v033-*/result.json"))
        before_uninstall_links = legacy_shortcut_digests()

    remove = steps["uninstall-v0.3.5.6"] = {}
    uninstall_program(work, program, uninstaller, expected, database, remove)
    if cross_version:
        after_links = legacy_shortcut_digests()
        after = receipt["postUninstallObservation"] = observe_old_files(program, old_files, generations)
        cleanup_result = receipt["legacyProgramCleanup"] = {"status": "failed"}
        try:
            artifact_rows = verify_legacy_cleanup(program, reports, prior_legacy_reports, old_files,
                                                  protected, cleanup_result)
        except (CheckFailed, OSError, ValueError, KeyError) as error:
            cleanup_result["status"] = "failed"
            cleanup_result["error"] = safe_text(str(error))
        after_assets = legacy_uninstall_assets(program, old_uninstaller)
        all_present = old_links.keys() == after_links.keys() and old_artifacts.keys() == after_assets.keys()
        unchanged_uninstaller = old_artifacts == after_assets
        current_removed = not any(after["uninstallGenerations"][uninstaller.relative_to(program).as_posix()].values())
        actual_rows = artifact_rows if cleanup_result["status"] == "passed" else {}
        receipt["legacyGeneratedFiles"] = {
            "status": "retainedReleaseGap" if all_present and unchanged_uninstaller and current_removed else "failed",
            "allStillPresent": all_present,
            "oldUninstallerUnchanged": unchanged_uninstaller,
            "currentUninstallerFilesRemoved": current_removed,
            "paths": {name: actual_rows.get(name, {}).get("reason", "not reported") for name in generated},
            "actualReport": [{key: row[key] for key in ("path", "reason", "sha256") if key in row}
                             for row in actual_rows.values()],
            "shortcutChanges": {name: {"onInstall": digest,
                                       "afterUpgrade": post_upgrade_links.get(name),
                                       "beforeUninstall": before_uninstall_links.get(name),
                                       "afterUninstall": after_links.get(name)}
                                for name, digest in old_links.items()},
        }
    else:
        remove["shortcuts"] = observe_shortcuts(program)
    receipt["sameDirectoryWasReset"] = not remove["ownershipMarkerRemains"] and (not program.exists() or not any(program.iterdir()))

    reinstall = steps["reinstall-v0.3.5.6"] = {}
    prepared = plan_install(work, "reinstall-same", program, media, (program / MARKER).exists(), reinstall)
    if prepared is None:
        detail = reinstall["preview"].get("diagnostic", [])
        require(any("Nonempty unowned directory" in line for line in detail),
                "Unexpected same-directory reinstall preview failure.")
        reinstall["sameDirectoryRefusal"] = reinstall.pop("preview")
        reinstall["rootChoice"] = "new clean program directory; original knowledge left in place"
        program = work / "PmlTrigger Program Reinstall"
        prepared = plan_install(work, "reinstall-clean", program, media, False, reinstall)
        require(prepared is not None, "Clean-directory reinstall preview failed.")
    else:
        reinstall["rootChoice"] = "same program directory"
    check_files(work, expected, database)
    final_uninstaller = install(work, "reinstall", program, reports, media, release, prepared, reinstall)
    check_files(work, expected, database)
    reinstall["retained"] = len(expected)
    reinstall["shortcuts"] = observe_shortcuts(program)
    if cross_version:
        verify_legacy_protected(work / "PmlTrigger Program", protected)
    if cleanup:
        uninstall_program(work, program, final_uninstaller, expected, database, steps.setdefault("control-cleanup", {}),
                          label="control-cleanup")

    require(not receipt.get("workbenchCheckError"), "Live Workbench guard verification failed.")
    require(reinstall["rootChoice"] == "same program directory", "Same-directory reinstall was refused.")
    if cross_version:
        require(cleanup_result["status"] == "passed",
                "Approved legacy cleanup did not pass: " + str(cleanup_result.get("error")))
        require(receipt["legacyGeneratedFiles"]["status"] == "retainedReleaseGap",
                "The hosted fixture did not confirm the exact disposition of the generated files.")
        require(not receipt["legacyGeneratedFiles"]["paths"],
                "Legacy program cleanup passed; old generated uninstall files and shortcuts remain a release gap.")


def main():
    try:
        temp = hosted_runner()
    except (Refusal, OSError, KeyError) as error:
        print("REFUSED before downloads or installation:", safe_text(str(error)), file=sys.stderr)
        return 3
    version = sys.getwindowsversion()
    receipt = {
        "status": "failed",
        "scope": "Real installers, generated unsigned candidate and synthetic user data",
        "commit": os.environ["GITHUB_SHA"],
        "runner": {
            "environment": os.environ["RUNNER_ENVIRONMENT"], "imageOS": os.environ.get("ImageOS"),
            "imageVersion": os.environ.get("ImageVersion"), "build": version.build,
            "elevated": True, "filesystem": fs_type(temp), "volume": temp.drive,
        },
        "steps": {},
        "scenarios": {},
        "unverified": ["ordinary-user UAC", "live AVEVA or MCP data", "full reset and first use",
                       "Workbench-created preset or knowledge item readback"],
    }
    expected_errors = (CheckFailed, OSError, ValueError, KeyError, StopIteration, subprocess.TimeoutExpired, sqlite3.Error)
    try:
        require(not registrations(), "AppId already registered on the runner. Lifecycle refused.")
        reports = Path(os.environ["LOCALAPPDATA"]).resolve() / "YuzuhaToolkit" / "SetupReports"
        require(not reports.exists(), "Existing PmlTwin setup reports on the runner. Lifecycle refused.")
        work = Path(tempfile.mkdtemp(dir=temp, prefix="PmlTwin QA ")).resolve()
        receipt["runner"]["fixtureRoot"] = "$RUNNER_TEMP/" + work.name
        steps = receipt["steps"]
        old = fetch_release(work, OLD, steps.setdefault("media-0.3.3", {}))
        public_media = fetch_release(work, NEW, steps.setdefault("media-public-0.3.5.6", {}))
        compile_root = work / "Build"
        compile_root.mkdir()
        build = runpy.run_path(str(Path(__file__).with_name("hosted_lifecycle_candidate.py")))["build_candidate"]
        candidate = steps["candidate"] = {}
        media = build(compile_root, Path(__file__).resolve().parents[2], public_media, NEW,
                      candidate, require, sha, safe_text)
        release = replace(NEW, setup_size=candidate["setupBytes"], setup_sha=candidate["setupSha256"])
        for label in ("clean", "upgrade"):
            result = receipt["scenarios"][label] = {"status": "failed", "candidateSha256": release.setup_sha}
            print(f"Lifecycle scenario: {label}", flush=True)
            try:
                run_lifecycle(work / label, reports, label, old, release, media, result, cleanup=(label == "clean"))
                result["status"] = "passed"
            except expected_errors as error:
                result["error"] = safe_text(str(error))
        if all(item["status"] == "passed" for item in receipt["scenarios"].values()):
            receipt["status"] = "passed"
            return 0
        return 1
    except expected_errors as error:
        receipt["error"] = safe_text(str(error))
        return 1
    finally:
        print("PMLTWIN_LIFECYCLE_RECEIPT=" + json.dumps(receipt, ensure_ascii=True), flush=True)
        with Path(os.environ["GITHUB_STEP_SUMMARY"]).open("a", encoding="utf-8") as output:
            output.write("\n## PmlTwin hosted installer repair validation\n\n")
            output.write("One generated candidate was used in both paths. All workspaces are synthetic.\n\n")
            upgrade = receipt["scenarios"].get("upgrade", {})
            cleanup = upgrade.get("legacyProgramCleanup", {})
            gap = upgrade.get("legacyGeneratedFiles", {})
            output.write(f"- Approved legacy program cleanup: {cleanup.get('status', 'not reached')}\n")
            output.write(f"- Generated uninstall files and shortcuts: {gap.get('status', 'not reached')}\n")
            output.write(f"- Overall release gate: {receipt['status']}\n\n")
            output.write("\x60\x60\x60json\n" + json.dumps(receipt, indent=2, ensure_ascii=True) + "\n\x60\x60\x60\n")


if __name__ == "__main__":
    raise SystemExit(main())

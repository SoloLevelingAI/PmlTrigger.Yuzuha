"""Exercise pinned public PmlTwin packages only on this GitHub-hosted test branch."""

import ctypes
import hashlib
import json
import os
import re
import shutil
import sqlite3
import stat
import subprocess
import sys
import tempfile
import time
import zipfile
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

REPOSITORY = "SoloLevelingAI/PmlTrigger.Yuzuha"
REF = "refs/heads/codex/qa/windows-lifecycle-20261204-bf31"
APP_ID = "{6F551950-F3A9-4D2F-B771-145415993095}_is1"
OWNER = "Yuzuha.Inno.Plan.v2"
BRIDGE = "setup/Yuzuha.SetupBridge.exe"
MANIFEST = ".setup-payload.json"
MARKER = ".yuzuha-inno.json"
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
        exe, ["/LANG=english", *SILENT, "/NOICONS", f"/DIR={program}", f"/PLAN={plan}",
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


def uninstall_program(work, program, uninstaller, expected, database, record):
    record["resolvedFrom"] = "Windows Uninstall registration"
    guard_report = work / "uninstall-preflight.txt"
    record["preflight"] = command(
        program / BRIDGE, ["check-program-remove", program, f"--report={guard_report}"], timeout=60,
    )
    if guard_report.is_file():
        record["preflight"]["message"] = safe_text(guard_report.read_text(encoding="utf-8-sig"))
    require(record["preflight"]["exit"] == 0, "Installed helper refused uninstall preflight.")
    require(uninstaller.with_suffix(".dat").is_file(), "Registered uninstaller has no matching Inno data file.")
    log = work / "uninstall-inno.log"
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


def run_lifecycle(temp, receipt):
    require(not registrations(), "AppId already registered on the runner. Lifecycle refused.")
    reports = Path(os.environ["LOCALAPPDATA"]).resolve() / "YuzuhaToolkit" / "SetupReports"
    require(not reports.exists(), "Existing PmlTwin setup reports on the runner. Lifecycle refused.")
    work = Path(tempfile.mkdtemp(dir=temp, prefix="PmlTwin QA ")).resolve()
    receipt["runner"]["fixtureRoot"] = "$RUNNER_TEMP/" + work.name
    steps = receipt["steps"]
    cross_version = receipt["scenario"] == "upgrade"
    old_media = None
    if cross_version:
        old_media = fetch_release(work, OLD, steps.setdefault("media-0.3.3", {}))
    new_media = fetch_release(work, NEW, steps.setdefault("media-0.3.5.6", {}))
    expected = seed_external(work)
    program = work / "PmlTrigger Program"

    release, media = (OLD, old_media) if cross_version else (NEW, new_media)
    first = steps[f"initial-v{release.version}"] = {}
    prepared = plan_install(work, "initial", program, media, False, first)
    require(prepared is not None, "Clean-install preview failed.")
    check_files(work, expected, None)
    uninstaller = install(work, "initial", program, reports, media, release, prepared, first)
    check_files(work, expected, None)
    database = seed_local_knowledge(work, program, expected)
    first["retained"] = len(expected)
    receipt["fixtureSha256"] = expected

    if cross_version:
        upgrade = steps["upgrade-v0.3.5.6"] = {}
        prepared = plan_install(work, "upgrade", program, new_media, True, upgrade)
        require(prepared is not None, "New package could not preview the in-place upgrade.")
        check_files(work, expected, database)
        uninstaller = install(work, "upgrade", program, reports, new_media, NEW, prepared, upgrade)
        check_files(work, expected, database)
        upgrade["retained"] = len(expected)

    remove = steps["uninstall-v0.3.5.6"] = {}
    uninstall_program(work, program, uninstaller, expected, database, remove)

    reinstall = steps["reinstall-v0.3.5.6"] = {}
    prepared = plan_install(work, "reinstall-same", program, new_media, (program / MARKER).exists(), reinstall)
    if prepared is None:
        detail = reinstall["preview"].get("diagnostic", [])
        require(any("Nonempty unowned directory" in line for line in detail),
                "Unexpected same-directory reinstall preview failure.")
        reinstall["sameDirectoryRefusal"] = reinstall.pop("preview")
        reinstall["rootChoice"] = "new clean program directory; original knowledge left in place"
        program = work / "PmlTrigger Program Reinstall"
        prepared = plan_install(work, "reinstall-clean", program, new_media, False, reinstall)
        require(prepared is not None, "Clean-directory reinstall preview failed.")
    else:
        reinstall["rootChoice"] = "same program directory"
    check_files(work, expected, database)
    install(work, "reinstall", program, reports, new_media, NEW, prepared, reinstall)
    check_files(work, expected, database)
    reinstall["retained"] = len(expected)

def main():
    try:
        temp = hosted_runner()
    except (Refusal, OSError, KeyError) as error:
        print("REFUSED before downloads or installation:", safe_text(str(error)), file=sys.stderr)
        return 3
    scenario = os.environ.get("PMLTWIN_TEST_SCENARIO")
    if scenario not in ("upgrade", "clean"):
        print("REFUSED: Choose the approved upgrade or clean scenario.", file=sys.stderr)
        return 3
    version = sys.getwindowsversion()
    receipt = {
        "scenario": scenario,
        "status": "failed",
        "scope": "Real public installers, synthetic user data, no AVEVA runtime",
        "commit": os.environ["GITHUB_SHA"],
        "runner": {
            "environment": os.environ["RUNNER_ENVIRONMENT"], "imageOS": os.environ.get("ImageOS"),
            "imageVersion": os.environ.get("ImageVersion"), "build": version.build,
            "elevated": True, "filesystem": fs_type(temp), "volume": temp.drive,
        },
        "steps": {},
    }
    try:
        run_lifecycle(temp, receipt)
        internal_error_phases = [
            name for name, phase in receipt["steps"].items() if phase.get("setup", {}).get("internalErrors")
        ]
        require(not internal_error_phases, "Inno logged internal errors in " + ", ".join(internal_error_phases))
        receipt["status"] = "passed"
        return 0
    except (CheckFailed, OSError, ValueError, KeyError, subprocess.TimeoutExpired, sqlite3.Error) as error:
        receipt["error"] = safe_text(str(error))
        return 1
    finally:
        print("PMLTWIN_LIFECYCLE_RECEIPT=" + json.dumps(receipt, ensure_ascii=True), flush=True)
        with Path(os.environ["GITHUB_STEP_SUMMARY"]).open("a", encoding="utf-8") as output:
            output.write("\n## PmlTwin published Windows installer lifecycle\n\n")
            output.write("Real Setup and registered uninstaller, synthetic data, no AVEVA or license test.\n\n")
            output.write("\x60\x60\x60json\n" + json.dumps(receipt, indent=2, ensure_ascii=True) + "\n\x60\x60\x60\n")


if __name__ == "__main__":
    raise SystemExit(main())

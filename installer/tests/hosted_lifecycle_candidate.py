"""Build the hosted QA candidate from fixed public runtime and compiler inputs."""
import json
import os
import pathlib
import runpy
import shutil
import subprocess
import zipfile

INNO_URL = "https://github.com/jrsoftware/issrc/releases/download/is-7_1_1/innosetup-7.1.1-x64.exe"
INNO_SHA = "8a5a6711c3766a6e5fb74f280ba0e3551e719ce94538d901fdbd1f8f9920b3f0"
ISCC_SHA = "e0f9f1dc32032650c6629f6dee41eb6d20ba140e4e3c07c25d8a24f9ba781644"
UNPACKER_URL = "https://github.com/jrathlev/InnoUnpacker-Windows-GUI/releases/download/ui_2_2_14/innounp-2.zip"
UNPACKER_ZIP_SHA = "078ddb005aa17e669f0b5545980bff92200f7401418174172dca0d75f9e5d8f0"
UNPACKER_SHA = "516be0ae6b7d7e402e31e6bc2c9f81f6f0b5552beb68e88676da7af4bd95b16d"
DOTNET_SDK = "11.0.100"
MANIFEST = ".setup-payload.json"
BRIDGE = "setup/Yuzuha.SetupBridge.exe"
SKIN_FILES = ("Core30Frame.dll", "core30-setup-art.png", "core30-apache-license.txt")


def build_candidate(work, checkout, public_media, release, receipt, require, sha, safe_text):
    def invoke(label, args, *, env=None, timeout=180):
        log = work / f"{label}.log"
        # These inputs and commands run only after the lifecycle harness authenticates the hosted runner.
        print(f"Candidate phase: {label}", flush=True)
        with log.open("xb") as stream:
            result = subprocess.run(
                [str(arg) for arg in args], cwd=work, env=env, stdin=subprocess.DEVNULL,
                stdout=stream, stderr=subprocess.STDOUT, timeout=timeout,
                creationflags=subprocess.CREATE_NO_WINDOW,
            )
        text = log.read_text(encoding="utf-8-sig", errors="replace").splitlines()
        phases[label] = {"exit": result.returncode}
        if result.returncode:
            phases[label]["tail"] = [safe_text(line) for line in text[-22:]]
        require(result.returncode == 0, f"Candidate build failed at {label}.")
        return text

    def fetch(label, filename, url, digest):
        target = work / filename
        invoke(label, ["curl.exe", "--fail", "--silent", "--show-error", "--location",
                       "--proto", "=https", "--proto-redir", "=https", "--retry", "2",
                       "--retry-max-time", "130", "--max-time", "110", "--output", target, url])
        require(sha(target) == digest, f"{label} hash mismatch.")
        return target

    def extract(label, setup, destination):
        destination.mkdir()
        invoke(label, [unpacker, "-x", "-b", "-q", "-n", "-o", f"-d{destination}", setup])

    def checked_path(name):
        path = pathlib.PurePosixPath(name)
        require(path.as_posix() == name and not path.is_absolute() and ".." not in path.parts
                and "\\" not in name and ":" not in name, "Invalid candidate payload path.")
        return path

    def payload_file(root, name):
        path = root / "{app}" / checked_path(name)
        if not path.is_file() and name in (BRIDGE, "setup/Newtonsoft.Json.dll", MANIFEST):
            # Inno deduplicates the installed bytes with the earlier internal helper entry.
            return root / "{tmp}" / pathlib.PurePosixPath(name).name
        return path

    phases = receipt["commands"] = {}
    receipt["pinnedInputs"] = {
        "innounpArchive": UNPACKER_ZIP_SHA, "innounp": UNPACKER_SHA, "innoArchive": INNO_SHA,
        "iscc": ISCC_SHA, "dotnetSdk": DOTNET_SDK, "publishedSetup": release.setup_sha,
        "publishedAgent": release.bundle_sha,
    }
    require(sha(public_media / release.setup) == release.setup_sha, "Public Setup changed after verification.")
    unpack_zip = fetch("download-extractor", "innounp-2.zip", UNPACKER_URL, UNPACKER_ZIP_SHA)
    unpacker = work / "innounp.exe"
    with zipfile.ZipFile(unpack_zip) as archive, archive.open("innounp.exe") as source, unpacker.open("xb") as target:
        shutil.copyfileobj(source, target)
    require(sha(unpacker) == UNPACKER_SHA, "Pinned extractor executable mismatch.")
    inno = fetch("download-Inno-7.1.1", "innosetup.exe", INNO_URL, INNO_SHA)
    tool = work / "Compiler"
    extract("unpack-Inno", inno, tool)
    compiler = tool / "{app}" / "ISCC.exe"
    require(compiler.is_file() and sha(compiler) == ISCC_SHA, "Pinned Inno compiler executable mismatch.")

    archive = work / "Published"
    extract("unpack-published-Setup", public_media / release.setup, archive)
    published_manifest = public_media / MANIFEST
    require(sha(payload_file(archive, MANIFEST)) == sha(published_manifest),
            "Public Agent manifest and extracted Setup manifest differ.")
    manifest = json.loads(published_manifest.read_text(encoding="utf-8-sig"))
    require(manifest["version"] == release.version and manifest["scope"] == "program",
            "Published runtime payload is not the expected program-only version.")
    program = work / "Payload"
    program.mkdir()
    original = {}
    for item in manifest["files"]:
        name, digest = item["path"], item["sha256"]
        require(name not in original, "Duplicate manifest payload path.")
        source = payload_file(archive, name)
        require(source.is_file() and sha(source) == digest, f"Published payload hash mismatch: {name}")
        target = program / checked_path(name)
        target.parent.mkdir(parents=True, exist_ok=True)
        with source.open("rb") as incoming, target.open("xb") as outgoing:
            shutil.copyfileobj(incoming, outgoing)
        original[name] = digest

    (work / "global.json").write_text(
        json.dumps({"sdk": {"version": DOTNET_SDK, "rollForward": "disable", "allowPrerelease": False}}),
        encoding="utf-8",
    )
    config = work / "NuGet.Offline.Config"
    config.write_text("<configuration><packageSources><clear /></packageSources></configuration>", encoding="utf-8")
    env = os.environ.copy()
    env.update(DOTNET_CLI_HOME=str(work / "Dotnet"), NUGET_PACKAGES=str(work / "Packages"),
               DOTNET_CLI_TELEMETRY_OPTOUT="1", DOTNET_NOLOGO="1", MSBUILDDISABLENODEREUSE="1")
    require(invoke("dotnet-version", ["dotnet", "--version"], env=env)[-1].strip() == DOTNET_SDK,
            "Runner did not select the pinned .NET SDK.")
    bridge_out = work / "Bridge"
    build_flags = ["-c", "Release", "--disable-build-servers", "-v:minimal", f"-p:RestoreConfigFile={config}",
                   "-p:AutomaticallyUseReferenceAssemblyPackages=false", "-p:NuGetAudit=false"]
    invoke("compile-SetupBridge", ["dotnet", "build", checkout / "installer/SetupBridge/SetupBridge.csproj",
                                   "-o", bridge_out, *build_flags], env=env)
    invoke("compile-SetupTests", ["dotnet", "build", checkout / "installer/tests/SetupTests.csproj",
                                  "-o", work / "Tests", *build_flags], env=env)
    unit_temp = work / "UT"
    unit_temp.mkdir()
    unit_env = dict(env, TEMP=str(unit_temp), TMP=str(unit_temp))
    tests = invoke("run-SetupTests", [work / "Tests/SetupTests.exe"], env=unit_env)
    require(any("registered uninstall identity" in line and line.startswith("PASS:") for line in tests),
            "Precise uninstall-process regression did not report success.")
    require(any(line.startswith("PASS: exact legacy file cleanup") for line in tests),
            "Legacy file ownership regression did not report success.")
    receipt["unitChecks"] = sum(line.startswith("PASS:") for line in tests)
    receipt["junctionFixture"] = (
        "skipped" if any(line.startswith("SKIP: Windows refused creation of the isolated junction fixture.")
                         for line in tests) else "passed"
    )
    bridge = bridge_out / "Yuzuha.SetupBridge.exe"
    require(sha(bridge_out / "Newtonsoft.Json.dll") == original["setup/Newtonsoft.Json.dll"],
            "New bridge did not use the public runtime JSON dependency.")
    shutil.copyfile(bridge, program / BRIDGE)
    manifest_items = {row["path"]: row for row in manifest["files"]}
    manifest_items[BRIDGE]["sha256"] = sha(bridge)
    sums = program / "SHA256SUMS.txt"
    sums.write_text("".join(f"{row['sha256']}  {row['path']}\n" for row in manifest["files"] if row["path"] != sums.name),
                    encoding="utf-8", newline="\n")
    manifest_items[sums.name]["sha256"] = sha(sums)
    candidate_manifest = program / MANIFEST
    candidate_manifest.write_text(json.dumps(manifest, indent=2), encoding="utf-8", newline="\n")
    changed = [name for name, old in original.items() if manifest_items[name]["sha256"] != old]
    require(set(changed) == {BRIDGE, sums.name}, "Unexpected change to the public application runtime.")

    retained = work / "retained-program-files.iss"
    packaging = runpy.run_path(str(checkout / "installer/build.py"))
    packaging["write_retained_file_entries"](program, retained)
    media = work / "Candidate"
    media.mkdir()
    compile_log = invoke("compile-Inno-candidate", [compiler, f"/DPayloadDir={program}", f"/DOutputDir={media}",
                         f"/DAppVersion={release.version}", f"/DRetainedFileEntries={retained}",
                         checkout / "installer/Yuzuha.iss"], timeout=360)
    require(any("Compiler engine version: Inno Setup 7.1.1" in line for line in compile_log), "Compiler version mismatch.")
    installer = media / release.setup
    setup_digest = sha(installer)
    require(setup_digest != release.setup_sha, "Repack reproduced the unrepaired public binary.")
    # Record exactly what the job will use, including if a later content check fails.
    receipt.update(exe=installer.name, setupSha256=setup_digest, setupBytes=installer.stat().st_size,
                   bridgeSha256=sha(bridge), manifestSha256=sha(candidate_manifest), changedRuntimeFiles=changed)
    print("PMLTWIN_CANDIDATE_SHA256=" + setup_digest, flush=True)
    readback = work / "Candidate Readback"
    extract("unpack-candidate", installer, readback)
    for row in manifest["files"]:
        require(sha(payload_file(readback, row["path"])) == row["sha256"], f"Built Setup payload mismatch: {row['path']}")
    require(sha(payload_file(readback, MANIFEST)) == sha(candidate_manifest), "Candidate used a stale manifest.")
    for name in SKIN_FILES:
        require(sha(readback / "{tmp}" / name) == sha(archive / "{tmp}" / name),
                f"Installer-only visual asset changed: {name}")
    receipt["verifiedProgramFiles"] = len(manifest["files"])
    receipt["verifiedInstallerAssets"] = len(SKIN_FILES)
    shutil.copyfile(candidate_manifest, media / MANIFEST)
    shutil.copytree(program / "setup", media / "setup")
    shutil.copytree(program / "skill", media / "skill")
    return media

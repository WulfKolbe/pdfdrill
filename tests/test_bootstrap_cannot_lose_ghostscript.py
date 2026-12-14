"""
A Claude.ai chat stopped because Ghostscript was missing (owner, 2026-12-14). `bootstrap.sh` asked apt for Ghostscript and
several GB of TeX in one call, hid the error and said "ready"; the program's advice, `sudo apt-get install ghostscript`,
fails twice in a fresh sandbox: there is no sudo, and the package list is empty.
"""
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from pdfdrill import pdf_reading                                   # noqa: E402


def _run(tmp_path, *args, broken=(), network=True):
    """bootstrap.sh with a PATH of our own: an apt-get that "installs" what it is asked for, one call at a time."""
    bin_ = tmp_path / "bin"
    bin_.mkdir()
    for tool in ("bash", "dirname", "tail", "env", "head", "touch", "chmod", "cat"):
        (bin_ / tool).symlink_to(subprocess.run(["which", tool], capture_output=True, text=True).stdout.strip())

    def script(name, body):
        (bin_ / name).write_text("#!/bin/bash\n" + body)
        (bin_ / name).chmod(0o755)
    script("id", "echo 0\n")
    script("pip", "exit 0\n")
    script("python3", "exit 0\n")
    script("apt-get", f'''echo "$*" >> {tmp_path}/apt.log
[ {int(network)} = 1 ] || {{ echo "E: Could not resolve archive.ubuntu.com"; exit 100; }}
for b in {" ".join(broken)}; do case " $* " in *" $b "*) echo "E: Unable to locate package $b"; exit 100;; esac; done
case " $* " in *" ghostscript "*) printf '#!/bin/bash\\necho 10.0\\n' > {bin_}/gs; chmod 755 {bin_}/gs;; esac
case " $* " in *" poppler-utils "*) printf '#!/bin/bash\\necho poppler\\n' > {bin_}/pdftotext; chmod 755 {bin_}/pdftotext;; esac
exit 0
''')
    p = subprocess.run([str(bin_ / "bash"), str(ROOT / "bootstrap.sh"), *args], capture_output=True, text=True,
                       env={"PATH": str(bin_), "HOME": str(tmp_path)})
    log = tmp_path / "apt.log"
    return p, log.read_text().splitlines() if log.exists() else []


def test_a_broken_tex_package_does_not_take_ghostscript_with_it(tmp_path):
    p, calls = _run(tmp_path, broken=("texlive-science", "dvisvgm"))
    assert p.returncode == 0 and "pdfdrill ready" in p.stdout, p.stdout + p.stderr
    installs = [c for c in calls if " install " in c]
    assert "ghostscript" in installs[0] and "texlive" not in installs[0]
    assert "skipped texlive-science" in p.stdout


def test_required_installs_no_tex(tmp_path):
    p, calls = _run(tmp_path, "--required")
    assert p.returncode == 0 and not any("texlive" in c for c in calls)


def test_without_a_network_it_fails_and_says_what_to_do(tmp_path):
    p, _ = _run(tmp_path, "--required", network=False)
    assert p.returncode == 1 and "pdfdrill ready" not in p.stdout
    assert "Could not resolve" in p.stdout                         # apt's own words are shown
    assert "gs" in p.stderr and "archive.ubuntu.com" in p.stderr and "GO ON WITH THE WORK" in p.stderr


def test_the_advice_runs_as_root_without_sudo(monkeypatch):
    monkeypatch.setattr(os, "geteuid", lambda: 0)
    assert pdf_reading.apt_install_command("ghostscript") == "apt-get update; apt-get install -y ghostscript"
    monkeypatch.setattr(os, "geteuid", lambda: 1000)
    monkeypatch.setattr(pdf_reading.shutil, "which", lambda _: "/usr/bin/sudo")
    assert pdf_reading.apt_install_command("ghostscript").count("sudo ") == 2


def test_the_message_and_the_skill_name_the_command():
    assert "bootstrap.sh --required" in pdf_reading.gs_missing_message()
    skill = (ROOT / ".claude/skills/pdfdrill/SKILL.md").read_text(encoding="utf-8")
    assert skill.index("bootstrap.sh --required") < skill.index("MANDATORY PREFLIGHT")

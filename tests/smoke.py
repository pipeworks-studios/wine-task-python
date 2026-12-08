# Copyright (c) 2026 Pipeworks Studios
# All rights reserved.

"""Black-box container smoke tests; host Python >=3.11, standard library only."""

import argparse
import json
import subprocess
import sys
import time
import unittest
import uuid


def engine(*args, **kwargs):
    return subprocess.run(
        [OPTIONS.engine, *args],
        text=True,
        capture_output=True,
        timeout=kwargs.pop("timeout", 120),
        **kwargs,
    )


def run(*command, options=(), input=None):
    return engine(
        "run", "--rm", "-i", "--network=none", "--cpus=2",
        "--memory=2g", "--memory-swap=2g",
        *options, OPTIONS.image, *command, input=input,
    )


class SmokeTests(unittest.TestCase):
    def successful(self, result):
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        return result.stdout.strip()

    def python(self, code, *args, options=()):
        return run("python", "-", *args, options=options, input=code)

    def test_tools_and_minimal_packages(self):
        self.successful(self.python("""
import os, pathlib, subprocess, sys
assert sys.version_info >= (3, 11)
assert os.getuid() == 1000
assert os.getcwd() == '/workspace'
assert os.access('.', os.W_OK)
assert os.environ['WINEARCH'] == 'win64'
assert os.environ['WINEDEBUG'] == '-all'
assert os.environ['WINEDLLOVERRIDES'] == 'winemenubuilder.exe=d'
assert pathlib.Path('/proc/1/comm').read_text().strip() == 'tini'
assert not list(pathlib.Path(os.environ['WINEPREFIX']).iterdir())
assert not pathlib.Path.home().joinpath('.wine').exists()
packages = subprocess.check_output(
    ['dpkg-query', '-W', '-f=${binary:Package} ${db:Status-Status}\\\\n'],
    text=True,
)
installed = {line.split()[0] for line in packages.splitlines()
             if line.endswith(' installed')}
assert {'wine', 'wine64', 'python3', 'tini'} <= installed, installed
assert not {'xvfb', 'xauth', 'wine32', 'wine-mono', 'wine-gecko', 'winetricks'} & installed
assert not any(':i386' in package for package in installed)
print(sys.version)
"""))
        self.assertRegex(self.successful(run("task", "--version")), r"Task version: v3\.")
        self.assertIn("wine-8.0", self.successful(run("wine", "--version")))
        self.assertRegex(self.successful(run()), r"Task version: v3\.")

    def test_native_arguments_and_exit_code(self):
        args = ["with spaces", 'a"quote', "", "$HOME; echo not-a-shell", "日本語"]
        output = self.successful(self.python(
            "import json, sys; print(json.dumps(sys.argv[1:]))", *args,
        ))
        self.assertEqual(json.loads(output), args)
        self.assertEqual(run("sh", "-c", "exit 23").returncode, 23)
        self.assertEqual(run("command-that-does-not-exist").returncode, 127)

    def test_task_executes_python(self):
        output = self.successful(run(
            "task", "--taskfile", "-", "verify",
            input="""version: '3'
tasks:
  verify:
    cmds:
      - python -c "print('TASK_PYTHON_OK')"
""",
        ))
        self.assertIn("TASK_PYTHON_OK", output)

    def test_prefix_isolation_and_arbitrary_uid(self):
        code = """
import os, pathlib
p = pathlib.Path(os.environ['WINEPREFIX'])
assert p.is_absolute() and p.stat().st_uid == os.getuid()
p.joinpath('writable').write_text('ok')
assert not p.joinpath('system.reg').exists()
print(p)
"""
        first = self.successful(self.python(code))
        second = self.successful(self.python(code))
        self.assertNotEqual(first, second)
        self.successful(self.python(code, options=("--user", "12345:12345")))

    def test_configurable_prefix_and_environment(self):
        self.successful(self.python("""
import os, pathlib
assert os.environ['WINEPREFIX'] == '/workspace/custom-prefix'
assert os.environ['WINEDEBUG'] == '+timestamp'
assert os.environ['WINEDLLOVERRIDES'] == ''
p = pathlib.Path(os.environ['WINEPREFIX'])
assert p.stat().st_uid == os.getuid()
p.joinpath('writable').touch()
""", options=(
            "-e", "WINEPREFIX=/workspace/custom-prefix",
            "-e", "WINEDEBUG=+timestamp", "-e", "WINEDLLOVERRIDES=",
        )))
        self.successful(self.python("""
import os
assert os.environ['WINEPREFIX'].startswith('/workspace/wine-prefix.')
""", options=("-e", "TMPDIR=/workspace")))

    def test_invalid_prefixes_fail_clearly(self):
        result = run("true", options=("-e", "WINEPREFIX=relative"))
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("absolute Linux path", result.stderr)
        result = run("true", options=("-e", "WINEPREFIX=/usr/local"))
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("writable and owned", result.stderr)

    def test_headless_windows_x64_execution(self):
        code = r"""
import os, pathlib, struct, subprocess
os.environ.pop('DISPLAY', None)
os.environ.pop('WAYLAND_DISPLAY', None)
# Cold prefix, no display server, no runtime networking or extra downloads.
assert not pathlib.Path(os.environ['WINEPREFIX'], 'system.reg').exists()
result = subprocess.run(
    ['wine', 'cmd.exe', '/d', '/c', 'echo HEADLESS_OK& exit /b 37'],
    text=True, capture_output=True, timeout=90,
)
assert result.returncode == 37, (result.returncode, result.stdout, result.stderr)
assert 'HEADLESS_OK' in result.stdout, (result.stdout, result.stderr)
subprocess.run(['wineserver', '-w'], check=True, timeout=30)
binary = pathlib.Path(os.environ['WINEPREFIX'], 'drive_c/windows/system32/cmd.exe').read_bytes()
offset = struct.unpack_from('<I', binary, 0x3c)[0]
assert binary[offset:offset + 4] == b'PE\0\0'
assert struct.unpack_from('<H', binary, offset + 4)[0] == 0x8664
print('Headless Windows x64 command and exit code verified')
"""
        for options in ((), ("--user", "12345:12345")):
            with self.subTest(options=options):
                self.successful(self.python(code, options=options))

    def test_init_forwards_sigterm(self):
        name = "wine-task-python-smoke-" + uuid.uuid4().hex
        code = (
            "import signal,sys,time; "
            "signal.signal(signal.SIGTERM, lambda *_: sys.exit(42)); "
            "print('READY', flush=True); time.sleep(120)"
        )
        try:
            self.successful(engine(
                "run", "-d", "--name", name, "--network=none",
                "--cpus=2", "--memory=2g", "--memory-swap=2g",
                OPTIONS.image, "python", "-u", "-c", code,
            ))
            deadline = time.monotonic() + 30
            while time.monotonic() < deadline:
                if "READY" in self.successful(engine("logs", name)):
                    break
                time.sleep(0.1)
            else:
                self.fail("Container did not become ready")
            self.successful(engine("stop", "--time", "5", name))
            self.assertEqual(
                self.successful(engine("inspect", "--format", "{{.State.ExitCode}}", name)),
                "42",
            )
        finally:
            engine("rm", "-f", name)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--engine", default="podman", choices=("podman", "docker"))
    parser.add_argument("--image", default="localhost/wine-task-python:local")
    OPTIONS = parser.parse_args()
    if sys.version_info < (3, 11):
        parser.error("Python >=3.11 is required")
    unittest.main(argv=[sys.argv[0]], verbosity=2)

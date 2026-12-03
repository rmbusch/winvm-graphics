"""Build the Windows guest payload alongside the platform-independent host CLI."""
import os
from pathlib import Path
import shutil
import subprocess

from setuptools import setup
from setuptools.command.build_py import build_py


class BuildWithProbe(build_py):
    def run(self):
        super().run()
        guest = Path(__file__).resolve().parent / "guest"
        dest = Path(self.build_lib).resolve() / "winvm_graphics/data"
        dest.mkdir(parents=True, exist_ok=True)
        for tool in ("probe", "present"):
            out = dest / f"d3d11-{tool}.exe"
            if os.name == "nt":
                script = "build.ps1" if tool == "probe" else "build-present.ps1"
                subprocess.run(["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass",
                                "-File", str(guest / script), "-OutputDirectory", str(dest)], check=True)
            else:
                if not shutil.which("mcs"):
                    raise RuntimeError("Building from source requires Mono's mcs compiler and mono-devel.")
                stem = tool.capitalize()
                args = ["mcs", "-unsafe", "-warnaserror+", "-optimize+", "-platform:x64", "-target:exe",
                        "-r:System.Web.Extensions", f"-out:{out}",
                        f"-resource:{guest / stem}.hlsl,{stem}.hlsl", str(guest / "D3D11.cs"), str(guest / f"{stem}.cs")]
                if tool == "present":
                    args.extend(["-r:System.Drawing", "-r:System.Windows.Forms",
                                 str(guest / "PresentGraphics.cs"), str(guest / "PresentWindow.cs")])
                subprocess.run(args, check=True)


setup(cmdclass={"build_py": BuildWithProbe})

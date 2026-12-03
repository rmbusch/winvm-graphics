# Build the Debian package

From the project root on Linux, use Python 3.9 or later and `dpkg-deb` 1.19 or later. After building the final release wheel, run

```sh
python3 packaging/build_deb.py dist/winvm_graphics-0.1.0-py3-none-any.whl
```

The builder writes `dist/winvm-graphics_0.1.0_amd64.deb` without root privileges, network access, or a rebuild of the Windows tools. It uses the compiled executables from the wheel. Package timestamps use `SOURCE_DATE_EPOCH` when set and default to zero. The default maintainer address is a placeholder for local builds. Supply `--maintainer 'Name <email>'` when building for distribution.

On amd64 Debian and Ubuntu the package uses `/usr/bin/python3` and installs `winvm-graphics` in `/usr/bin`. Its sole package dependency is the distribution's `python3` at version 3.9 or later. Select and install the virtualization backend for your host using the [project guide](../README.md). Installed documentation and copyright are under `/usr/share/doc/winvm-graphics`.

## Verify without installing

```sh
deb=dist/winvm-graphics_0.1.0_amd64.deb
dpkg-deb --info "$deb"
stage=$(mktemp -d)
dpkg-deb --extract "$deb" "$stage"
site="$stage/usr/lib/python3/dist-packages"
PYTHONPATH="$site" "$stage/usr/bin/winvm-graphics" --help
PYTHONPATH="$site" "$stage/usr/bin/winvm-graphics" export-probe "$stage/d3d11-probe.exe"
PYTHONPATH="$site" "$stage/usr/bin/winvm-graphics" export-probe --presentation "$stage/d3d11-present.exe"
rm -r -- "$stage"
```

With the wheel in `dist/`, run the packaging integration test on Linux.

```sh
python3 -m unittest discover -s tests -p test_packaging.py -v
```

# syntax=docker/dockerfile:1

ARG DOCKUR_BASE="dockurr/windows:6.06@sha256:16fd7c39a3e48bb946d29c59dc6015942e5b900a1fa5d7e5552053bfc48ee2ea"
ARG QEMU_BUILDER_BASE="registry.gitlab.com/qemu-project/qemu/qemu/debian:latest@sha256:d43dc085020eef4b836b7b5824e458f88851148f4b70fa838c4852d807f9c2f8"

FROM ${QEMU_BUILDER_BASE} AS base-deps

ARG DEBIAN_FRONTEND="noninteractive"
ARG QEMU_RENDER_REF="v1.2.0"
ARG QEMU_HELIOS_REF="helios-11.1.1"

RUN <<'EOF_BUILD_DEPS'
  set -eu
  apt-get update
  apt-get install --no-install-recommends -y \
    ccache \
    dpkg-dev \
    libvulkan-dev \
    python3-mako \
    python3-yaml
  rm -rf /var/lib/apt/lists/*
EOF_BUILD_DEPS

WORKDIR /src

RUN <<'EOF_VIRGL'
  set -eu
  git clone --depth=1 --branch "${QEMU_RENDER_REF}" \
    https://github.com/qemus/qemu-render.git /src/qemu-render
  virgl_ref="$(sed -n 's/^ARG VIRGL_REF="\([0-9a-f]\{40\}\)"$/\1/p' /src/qemu-render/Dockerfile)"
  if [ -z "$virgl_ref" ]; then
    echo "FAIL: could not resolve VIRGL_REF from qemu-render Dockerfile."
    exit 1
  fi
  git init /src/virglrenderer
  git -C /src/virglrenderer remote add origin https://gitlab.freedesktop.org/virgl/virglrenderer.git
  git -C /src/virglrenderer fetch --depth=1 origin "$virgl_ref"
  git -C /src/virglrenderer checkout --detach FETCH_HEAD

  multiarch="$(dpkg-architecture -qDEB_HOST_MULTIARCH)"
  meson setup /build-virgl /src/virglrenderer \
    --buildtype=release \
    --prefix=/usr/local \
    --libdir="lib/${multiarch}" \
    -Dplatforms=egl \
    -Dvenus=true \
    -Drender-server-worker=thread \
    -Dunstable-apis=true \
    -Dtests=false \
    -Dvideo=false
  meson compile -C /build-virgl
  meson install -C /build-virgl
  ldconfig
EOF_VIRGL

RUN <<'EOF_QEMU_SRC'
  set -eu
  git clone --depth=1 --branch "${QEMU_HELIOS_REF}" \
    https://github.com/winboat-org/qemu-helios.git /src/qemu
  meson subprojects download --sourcedir /src/qemu \
    keycodemapdb \
    berkeley-softfloat-3 \
    berkeley-testfloat-3
EOF_QEMU_SRC

FROM base-deps AS builder

# Pinned upstream commits verified with this patch stack.
ARG QEMU_WINDOWS_REF="21b0444a253624cf087d809e90f1c2caba392cc4"
ARG QEMU_VMVGA_REF="d5bb723f0f152440daf4e9dbc8c7568f6d40be4c"
ARG SVGA_VGPU_REF="a44d220cb476b6f6bec2d7526a7eb949b91cd88c"
ARG QEMU_EXTRA_CONFIGURE_ARGS=""

COPY patches /tmp/local-patches

RUN <<'EOF_FETCH_UPSTREAM'
  set -eu
  fetch_pinned() {
    local dest="$1" url="$2" ref="$3"
    git init "$dest"
    git -C "$dest" remote add origin "$url"
    git -C "$dest" fetch --depth=1 origin "$ref"
    git -C "$dest" checkout --detach FETCH_HEAD
  }
  fetch_pinned /src/qemu-windows https://github.com/qemus/qemu-windows.git "${QEMU_WINDOWS_REF}"
  fetch_pinned /src/qemu-vmvga   https://github.com/qemus/qemu-vmvga.git   "${QEMU_VMVGA_REF}"
  fetch_pinned /src/svga-vgpu    https://github.com/BirchWoodGod/svga-vgpu.git "${SVGA_VGPU_REF}"
EOF_FETCH_UPSTREAM

RUN <<'EOF_PATCH'
  set -eu
  export LC_ALL=C

  # Apply vetted BirchWoodGod/svga-vgpu patches onto qemu-vmvga.
  # 0003 and 0008 are intentionally excluded (non-applicable / superseded).
  for num in 0001 0002 0004 0005 0006 0007 0009 0010 0011 0012 0013 0014 0015 0016 0017; do
    patch="$(echo /src/svga-vgpu/patches/vmvga/${num}-*.patch)"
    echo "Applying svga-vgpu $(basename "$patch")..."
    git -C /src/qemu-vmvga apply --recount "$patch"
  done

  # Apply local WDDM 2.0 / D3D11 FL 11_0 / truthful RADV format emulation patches.
  for patch in /tmp/local-patches/*.patch; do
    [ -e "$patch" ] || continue
    echo "Applying local $(basename "$patch")..."
    git -C /src/qemu-vmvga apply --recount "$patch"
  done

  # Overlay patched qemu-vmvga hw/ onto Helios QEMU 11.1.1.
  cp -a /src/qemu-vmvga/hw/. /src/qemu/hw/

  # Apply upstream qemu-windows patches.
  for patch in /src/qemu-windows/patches/*.patch; do
    echo "Applying qemu-windows $(basename "$patch")..."
    git -C /src/qemu apply --recount --check "$patch"
    git -C /src/qemu apply --recount "$patch"
  done

  git -C /src/qemu diff --check
EOF_PATCH

RUN --mount=type=cache,target=/ccache <<'EOF_BUILD'
  set -eu
  mkdir -p /build /out
  cd /build

  export CC="ccache gcc"
  export CXX="ccache g++"
  export CCACHE_DIR="/ccache"
  export CCACHE_MAXSIZE="4G"

  multiarch="$(dpkg-architecture -qDEB_HOST_MULTIARCH)"
  export PKG_CONFIG_PATH="/usr/local/lib/${multiarch}/pkgconfig${PKG_CONFIG_PATH:+:$PKG_CONFIG_PATH}"
  export LD_LIBRARY_PATH="/usr/local/lib/${multiarch}${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
  export DEB_CFLAGS_MAINT_APPEND="-ffile-prefix-map=/src/qemu=."

  extra_cflags="$(dpkg-buildflags --get CFLAGS) $(dpkg-buildflags --get CPPFLAGS)"
  extra_ldflags="$(dpkg-buildflags --get LDFLAGS)"

  # shellcheck disable=SC2086
  /src/qemu/configure \
    --with-pkgversion="qemu-windows 11.2.23+vmvga-d3d11" \
    --target-list=x86_64-softmmu \
    --prefix=/usr \
    --libdir="/usr/lib/${multiarch}" \
    --libexecdir=/usr/lib/qemu \
    --sysconfdir=/etc \
    --localstatedir=/var \
    --mandir=/usr/share/man \
    --firmwarepath=/usr/share/qemu:/usr/share/seabios \
    --extra-cflags="$extra_cflags" \
    --extra-ldflags="$extra_ldflags" \
    --audio-drv-list=alsa,oss \
    --disable-af-xdp \
    --disable-blkio \
    --disable-brlapi \
    --disable-bzip2 \
    --disable-cocoa \
    --disable-containers \
    --disable-curl \
    --disable-docs \
    --disable-download \
    --disable-gtk \
    --disable-hvf \
    --disable-install-blobs \
    --disable-jack \
    --disable-libcbor \
    --disable-libiscsi \
    --disable-libnfs \
    --disable-libssh \
    --disable-linux-user \
    --disable-lzo \
    --disable-modules \
    --disable-pa \
    --disable-pipewire \
    --disable-rbd \
    --disable-rdma \
    --disable-relocatable \
    --disable-sdl \
    --disable-snappy \
    --disable-sndio \
    --disable-strip \
    --disable-tools \
    --disable-user \
    --disable-vde \
    --disable-vte \
    --disable-xen \
    --disable-xkbcommon \
    --enable-attr \
    --enable-bpf \
    --enable-cap-ng \
    --enable-capstone \
    --enable-curses \
    --enable-fdt \
    --enable-fuse \
    --enable-gnutls \
    --enable-kvm \
    --enable-libpmem \
    --enable-libusb \
    --enable-libudev \
    --enable-linux-aio \
    --enable-linux-io-uring \
    --enable-nettle \
    --enable-numa \
    --enable-opengl \
    --enable-pixman \
    --enable-png \
    --enable-seccomp \
    --enable-slirp \
    --enable-smartcard \
    --enable-spice \
    --enable-system \
    --enable-tcg \
    --enable-usb-redir \
    --enable-vhost-net \
    --enable-vhost-user \
    --enable-vhost-vdpa \
    --enable-virglrenderer \
    --enable-virtfs \
    --enable-vnc \
    --enable-vnc-jpeg \
    --enable-vnc-sasl \
    --enable-zstd \
    ${QEMU_EXTRA_CONFIGURE_ARGS}

  ninja -j"$(nproc)" qemu-system-x86_64
  ccache -s

  install -Dm755 /build/qemu-system-x86_64 /out/qemu-system-x86_64
  strip --strip-unneeded /out/qemu-system-x86_64

  readelf -Ws /out/qemu-system-x86_64 \
    | grep -Fq 'virgl_renderer_resource_get_info_ext' || {
      echo "FAIL: virglrenderer extended resource metadata missing."
      exit 1
    }
EOF_BUILD

# Optional target for standalone non-Docker QEMU users:
#   DOCKER_BUILDKIT=1 docker build --target binary --output type=local,dest=./out vmvga/
FROM scratch AS binary
COPY --from=builder /out/qemu-system-x86_64 /qemu-system-x86_64

# Default target: drop-in replacement image for dockurr/windows:6.06
FROM ${DOCKUR_BASE} AS dockur

COPY --from=builder /out/qemu-system-x86_64 /usr/bin/qemu-system-x86_64

RUN <<'EOF_VERIFY'
  set -eu
  binary=/usr/bin/qemu-system-x86_64
  ldd "$binary" | tee /tmp/ldd.out
  if grep -q 'not found' /tmp/ldd.out; then
    echo "FAIL: missing shared library dependency"
    exit 1
  fi
  rm -f /tmp/ldd.out
  LD_BIND_NOW=1 "$binary" --version | grep -F "QEMU emulator version 11.1.1"
  QEMU_MODULE_DIR=/nonexistent LD_BIND_NOW=1 "$binary" -device vmvga,help >/dev/null
  QEMU_MODULE_DIR=/nonexistent LD_BIND_NOW=1 "$binary" -device virtio-vga-gl,help | grep -F "host3d_blob_limit"
  grep -aFq "VMVGA_DEVCAP_OVERRIDE" "$binary"
  grep -aFq "VMVGA_CAP2_EXTRA" "$binary"
  grep -aFq "VMVGA_HP_QUEUE" "$binary"
  grep -aFq "VMVGA_GBMEM_MB" "$binary"
  echo "Verified patched qemu-system-x86_64 inside dockurr/windows!"
EOF_VERIFY

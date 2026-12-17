#!/usr/bin/env bash
# Build a small, self-contained ffmpeg with only what the app needs
# (RTSP input, H.264/HEVC + G.711/AAC decoding, AAC encoding, raw/MPEG-TS/MP4 output).
# License of the result: LGPL-2.1-or-later (no --enable-gpl / --enable-nonfree).
#
#   packaging/build-ffmpeg.sh [linux|windows|macos]     (default: the current system)
#
#   linux    on Linux: needs only glibc          -> packaging/build/ffmpeg/bin/ffmpeg
#   windows  cross-compiled on Linux with llvm-mingw (downloaded): needs nothing
#                                                -> packaging/build/ffmpeg-windows/bin/ffmpeg.exe
#   macos    on macOS, for the machine's architecture: needs only system libraries
#                                                -> packaging/build/ffmpeg-macos-<arch>/bin/ffmpeg
set -euo pipefail

FFMPEG_VERSION="${FFMPEG_VERSION:-9.1}"
NASM_VERSION="${NASM_VERSION:-3.02}"
LLVM_MINGW_VERSION="${LLVM_MINGW_VERSION:-20261215}"

case "$(uname -s)" in
    Darwin) HOST=macos ;;
    *) HOST=linux ;;
esac
TARGET="${1:-$HOST}"
ARCH="$(uname -m)"
[ "$ARCH" = aarch64 ] && ARCH=arm64

HERE="$(cd "$(dirname "$0")" && pwd)"
BUILD="$HERE/build"
SRC="$BUILD/src"
TOOLS="$BUILD/tools"
case "$TARGET" in
    linux) OUT="$BUILD/ffmpeg" ;;
    windows) OUT="$BUILD/ffmpeg-windows"; ARCH=x86_64 ;;
    macos) OUT="$BUILD/ffmpeg-macos-$ARCH" ;;
    *) echo "unknown target: $TARGET" >&2; exit 2 ;;
esac
mkdir -p "$SRC" "$TOOLS" "$OUT"

jobs() { getconf _NPROCESSORS_ONLN 2>/dev/null || echo 4; }

fetch() {  # fetch <url> <file>
    [ -f "$SRC/$2" ] || curl -fL --retry 3 -o "$SRC/$2" "$1"
}

# nasm: assembler for ffmpeg's optimized x86 code (built locally, not installed system-wide)
if [ "$ARCH" = x86_64 ] && [ ! -x "$TOOLS/bin/nasm" ]; then
    fetch "https://www.nasm.us/pub/nasm/releasebuilds/$NASM_VERSION/nasm-$NASM_VERSION.tar.xz" "nasm-$NASM_VERSION.tar.xz"
    rm -rf "$SRC/nasm-$NASM_VERSION" && tar -xf "$SRC/nasm-$NASM_VERSION.tar.xz" -C "$SRC"
    (cd "$SRC/nasm-$NASM_VERSION" && ./configure --prefix="$TOOLS" >/dev/null \
        && make -j"$(jobs)" >/dev/null && make install >/dev/null)
fi
export PATH="$TOOLS/bin:$PATH"

case "$TARGET" in
    linux)
        PLATFORM_FLAGS=(--enable-pthreads)
        EXE=ffmpeg STRIP=strip ;;
    macos)
        # Oldest macOS the app supports (PySide6 6.12 needs macOS 14).
        export MACOSX_DEPLOYMENT_TARGET=14.0
        PLATFORM_FLAGS=(--enable-pthreads --arch="$ARCH" --cc=clang)
        EXE=ffmpeg STRIP=strip ;;
    windows)
        # llvm-mingw: a complete Windows cross toolchain in one download (UCRT runtime).
        toolchain="$TOOLS/llvm-mingw-$LLVM_MINGW_VERSION-ucrt-ubuntu-22.04-x86_64"
        if [ ! -x "$toolchain/bin/x86_64-w64-mingw32-clang" ]; then
            archive="llvm-mingw-$LLVM_MINGW_VERSION-ucrt-ubuntu-22.04-x86_64.tar.xz"
            fetch "https://github.com/mstorsjo/llvm-mingw/releases/download/$LLVM_MINGW_VERSION/$archive" "$archive"
            tar -xf "$SRC/$archive" -C "$TOOLS"
        fi
        export PATH="$toolchain/bin:$PATH"
        PLATFORM_FLAGS=(
            --enable-cross-compile --target-os=mingw32 --arch=x86_64
            --cross-prefix=x86_64-w64-mingw32- --cc=x86_64-w64-mingw32-clang
            --enable-w32threads --extra-ldflags=-static
        )
        EXE=ffmpeg.exe STRIP=x86_64-w64-mingw32-strip ;;
esac

fetch "https://ffmpeg.org/releases/ffmpeg-$FFMPEG_VERSION.tar.xz" "ffmpeg-$FFMPEG_VERSION.tar.xz"
WORK="$BUILD/work-$TARGET-$ARCH"
rm -rf "$WORK" && mkdir -p "$WORK" && tar -xf "$SRC/ffmpeg-$FFMPEG_VERSION.tar.xz" -C "$WORK"
cd "$WORK/ffmpeg-$FFMPEG_VERSION"

# Neutral prefix: it is recorded in the binary (-buildconf), the build path is not.
./configure \
    --prefix=/usr/local \
    "${PLATFORM_FLAGS[@]}" \
    --disable-everything --disable-autodetect --disable-doc --disable-debug \
    --disable-shared --enable-static --enable-pic \
    --disable-ffplay --disable-ffprobe --enable-ffmpeg \
    --enable-network --enable-swscale --enable-swresample \
    --enable-protocol=file,pipe,tcp,udp,rtp,http \
    --enable-demuxer=rtsp,rtp,sdp,mov,mpegts,h264,hevc,aac,wav,pcm_alaw,pcm_mulaw \
    --enable-muxer=rawvideo,pcm_s16le,mpegts,mp4,mov,wav \
    --enable-decoder=h264,hevc,pcm_alaw,pcm_mulaw,pcm_s16le,aac \
    --enable-encoder=rawvideo,pcm_s16le,aac \
    --enable-parser=h264,hevc,aac \
    --enable-bsf=h264_mp4toannexb,hevc_mp4toannexb,dump_extradata,aac_adtstoasc,extract_extradata \
    --enable-filter=buffer,buffersink,abuffer,abuffersink,format,aformat,scale,aresample,null,anull,copy,acopy \
    >/dev/null

make -j"$(jobs)" >/dev/null

mkdir -p "$OUT/bin"
cp "$EXE" "$OUT/bin/$EXE"
chmod 755 "$OUT/bin/$EXE"
"$STRIP" "$OUT/bin/$EXE"
cp COPYING.LGPLv2.1 "$OUT/COPYING.LGPLv2.1"
cd "$HERE" && rm -rf "$WORK"
echo "ffmpeg $FFMPEG_VERSION ($TARGET $ARCH) built: $OUT/bin/$EXE"

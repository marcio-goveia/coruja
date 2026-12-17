#!/usr/bin/env bash
# Build a small, self-contained ffmpeg with only what the app needs
# (RTSP input, H.264/HEVC + G.711/AAC decoding, AAC encoding, raw/MPEG-TS/MP4 output).
# It links only against glibc, so it can be shipped inside every package.
# License of the result: LGPL-2.1-or-later (no --enable-gpl / --enable-nonfree).
set -euo pipefail

FFMPEG_VERSION="${FFMPEG_VERSION:-9.1}"
NASM_VERSION="${NASM_VERSION:-3.02}"

HERE="$(cd "$(dirname "$0")" && pwd)"
BUILD="$HERE/build"
SRC="$BUILD/src"
TOOLS="$BUILD/tools"
OUT="$BUILD/ffmpeg"
mkdir -p "$SRC" "$TOOLS" "$OUT"

fetch() {  # fetch <url> <file>
    [ -f "$SRC/$2" ] || curl -fL --retry 3 -o "$SRC/$2" "$1"
}

# nasm: assembler for ffmpeg's optimized x86 code (built locally, not installed system-wide)
if [ ! -x "$TOOLS/bin/nasm" ]; then
    fetch "https://www.nasm.us/pub/nasm/releasebuilds/$NASM_VERSION/nasm-$NASM_VERSION.tar.xz" "nasm-$NASM_VERSION.tar.xz"
    rm -rf "$SRC/nasm-$NASM_VERSION" && tar -xf "$SRC/nasm-$NASM_VERSION.tar.xz" -C "$SRC"
    (cd "$SRC/nasm-$NASM_VERSION" && ./configure --prefix="$TOOLS" >/dev/null \
        && make -j"$(nproc)" >/dev/null && make install >/dev/null)
fi
export PATH="$TOOLS/bin:$PATH"

fetch "https://ffmpeg.org/releases/ffmpeg-$FFMPEG_VERSION.tar.xz" "ffmpeg-$FFMPEG_VERSION.tar.xz"
rm -rf "$SRC/ffmpeg-$FFMPEG_VERSION" && tar -xf "$SRC/ffmpeg-$FFMPEG_VERSION.tar.xz" -C "$SRC"
cd "$SRC/ffmpeg-$FFMPEG_VERSION"

# Neutral prefix: it is recorded in the binary (-buildconf), the build path is not.
./configure \
    --prefix=/usr/local \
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

make -j"$(nproc)" >/dev/null

mkdir -p "$OUT/bin"
install -m 755 ffmpeg "$OUT/bin/ffmpeg"
strip "$OUT/bin/ffmpeg"
cp COPYING.LGPLv2.1 "$OUT/COPYING.LGPLv2.1"
echo "ffmpeg $FFMPEG_VERSION built: $OUT/bin/ffmpeg"

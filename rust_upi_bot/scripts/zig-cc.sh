#!/bin/sh
# zig cc wrapper cho cross-compile C deps (BoringSSL, zstd...) sang musl.
# zig ship sẵn sysroot musl đầy đủ (CRT + libc) → fix thiếu Scrt1.o/libgcc.
#
# Zig 0.13 target parser chỉ nhận triple 3 phần (arch-os-abi). cc-rs/cmake
# lại truyền triple 4 phần `arch-unknown-linux-musl` ở NHIỀU dạng:
#   1. --target=arch-unknown-linux-musl        (CFLAGS)
#   2. -target arch-unknown-linux-musl         (clang split-arg)
#   3. Chỗ khác ẩn (compilation-dir, --sysroot=...-unknown-*)
# → chiến lược thô: rewrite MỌI occurrence "-unknown-" → "-" trong MỌI arg.
# Không lo false-positive: rustc target không có thành phần nào chứa
# "-unknown-" hợp lệ trên musl/gnu.
#
# Ngoài ra, boring-sys2 v4.15.15 có bug CMake: khi build cho x86_64-linux-musl
# TRÊN host macOS-aarch64 vẫn cố compile file asm `apple-aarch64/*.S` (host
# arch/os, sai target). Zig cc fail parse target cho asm host → cả build vỡ.
# Fix: intercept trước — nếu bất kỳ input arg nào chứa "apple-aarch64/" →
# nạp file rỗng để compiler nuốt gọn tạo .o rỗng, make happy. Runtime KHÔNG
# dùng .o này vì linker chỉ link file target thật (x86_64/*.S trong cùng crate).
_has_apple_aarch64_input=0
new_args=""
for a in "$@"; do
  # Rewrite triple 4 phần → 3 phần (mọi dạng).
  case "$a" in
    *-unknown-linux-*)
      a=$(printf '%s' "$a" | sed 's/-unknown-linux-/-linux-/g')
      ;;
    *-unknown-none-*)
      a=$(printf '%s' "$a" | sed 's/-unknown-none-/-none-/g')
      ;;
  esac
  case "$a" in
    *apple-aarch64/*.S|*apple-aarch64/*.s)
      _has_apple_aarch64_input=1
      ;;
  esac
  # Rebuild args preserving spaces (quote each element with escaped single quotes).
  esc=$(printf '%s' "$a" | sed "s/'/'\\\\''/g")
  new_args="$new_args '$esc'"
done

if [ "$_has_apple_aarch64_input" = "1" ]; then
  # Extract output path (-o <path>) — assemble .o rỗng để make/cmake tiếp tục.
  _out=""
  _next_is_out=0
  eval "set -- $new_args"
  for a in "$@"; do
    if [ "$_next_is_out" = "1" ]; then
      _out="$a"
      _next_is_out=0
      continue
    fi
    case "$a" in
      -o) _next_is_out=1 ;;
      -o*) _out=$(printf '%s' "$a" | sed 's/^-o//') ;;
    esac
  done
  if [ -n "$_out" ]; then
    # Tạo obj rỗng valid cho target x86_64-linux-musl (0-byte cũng đủ với ar/link
    # tối thiểu — nếu linker phàn nàn thì assemble file .c rỗng thật).
    mkdir -p "$(dirname "$_out")" 2>/dev/null
    printf '' > "$_out"
    # Fallback: assemble file .c rỗng để có ELF object hợp lệ.
    _empty=$(mktemp -t zigcc_empty.XXXXXX.c) || _empty=""
    if [ -n "$_empty" ]; then
      printf '' > "$_empty"
      # Chỉ dùng flags an toàn: --target= + -c + -o. Bỏ flags asm/host.
      _tgt=""
      eval "set -- $new_args"
      for a in "$@"; do
        case "$a" in
          --target=*) _tgt="$a" ;;
        esac
      done
      zig cc $_tgt -c "$_empty" -o "$_out" 2>/dev/null || printf '' > "$_out"
      rm -f "$_empty"
    fi
    exit 0
  fi
fi

eval "set -- $new_args"
exec zig cc "$@"

#!/usr/bin/env python3
"""Guard os_sync_wait_on_address / os_sync_wake_by_address_any for iOS < 17.4.

In wine/dlls/ntdll/unix/sync.c, upstream writes:
  if (__builtin_available( macOS 14.4, * ))
Because '*' matches iOS 17.0, the branch is taken on iOS 17.0..17.3 where
os_sync_wait_on_address (introduced in iOS 17.4) is a NULL weak import, and
clang also emits -Wunguarded-availability-new when building with
-miphoneos-version-min=17.0. Tightening the check to (macOS 14.4, iOS 17.4, *)
falls back cleanly to __ulock_wait / __ulock_wake on iOS 17.0..17.3.
"""
import pathlib
import sys

PATH = pathlib.Path(sys.argv[1] if len(sys.argv) > 1 else "wine/dlls/ntdll/unix/sync.c")
OLD = "__builtin_available( macOS 14.4, * )"
NEW = "__builtin_available( macOS 14.4, iOS 17.4, * )"


def main() -> int:
    if not PATH.is_file():
        print(f"::error::{PATH} not found")
        return 1
    src = PATH.read_text()
    if NEW in src and OLD not in src:
        print(f"{PATH}: iOS 17.4 os_sync availability already patched")
        return 0
    if OLD not in src:
        print(f"::error::{PATH}: expected availability check {OLD!r} not found")
        return 1
    count = src.count(OLD)
    PATH.write_text(src.replace(OLD, NEW))
    print(f"{PATH}: patched {count} os_sync __builtin_available check(s) for iOS 17.4+")
    return 0


if __name__ == "__main__":
    sys.exit(main())

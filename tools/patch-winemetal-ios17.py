#!/usr/bin/env python3
"""Patch dxmt/src/winemetal/unix/winemetal_unix.c for iOS 17.0 compatibility.

1. MTLCopyAllDevices() is iOS 18+: wrap it in @available(iOS 18.0, *) with
   MTLCreateSystemDefaultDevice() fallback returning a +1 retained NSArray.
2. MTLResidencySet / newResidencySetWithDescriptor: / addResidencySet: /
   removeResidencySet: are iOS 18+: guard with @available(iOS 18.0, *) and
   erase id<MTLResidencySet> protocol annotations to id so clang emits zero
   -Wunguarded-availability-new warnings when building with -miphoneos-version-min=17.0.
"""
import pathlib
import re
import sys

PATH = pathlib.Path("dxmt/src/winemetal/unix/winemetal_unix.c")
MARKER = "madeira-bcd: ios17 compatibility"

HELPER = """
/* madeira-bcd: ios17 compatibility */
static NSArray<id<MTLDevice>> *madeira_copy_all_devices(void) {
  if (@available(iOS 18.0, macOS 10.11, *)) {
    return MTLCopyAllDevices();
  }
  id<MTLDevice> dev = MTLCreateSystemDefaultDevice();
  if (!dev) return [[NSArray alloc] init];
  NSArray *arr = [[NSArray alloc] initWithObjects:&dev count:1];
  [dev release];
  return arr;
}
"""


def wrap_residency_functions(src: str) -> tuple[str, int]:
    """Wrap any C/ObjC function body that mentions ResidencySet/residencySet in @available(iOS 18.0, *)."""
    lines = src.splitlines(keepends=True)
    out = []
    i = 0
    wrapped = 0
    while i < len(lines):
        line = lines[i]
        # Match top-level function definitions like `static int WMT...(void *obj) {` or `int ...(void *obj) {`
        if re.match(r"^(?:static\s+)?[A-Za-z_][A-Za-z0-9_*\s]+\([^;]*\)\s*\{\s*$", line) and not line.lstrip().startswith(("if ", "for ", "while ", "switch ")):
            # Collect brace-balanced function body
            depth = line.count("{") - line.count("}")
            j = i + 1
            while j < len(lines) and depth > 0:
                depth += lines[j].count("{") - lines[j].count("}")
                j += 1
            block = "".join(lines[i:j])
            if ("ResidencySet" in block or "residencySet" in block) and "@available(iOS 18.0" not in block:
                # Determine return type to emit safe fallback return
                sig = line.strip()
                is_void = sig.startswith("void ") or sig.startswith("static void ")
                ret_stmt = "    return;" if is_void else "    return 0;"
                body = "".join(lines[i + 1 : j - 1])
                # Replace id<MTLResidencySet> with id inside the function
                body = body.replace("id<MTLResidencySet>", "id")
                new_block = (
                    line
                    + "  if (@available(iOS 18.0, macOS 15.0, *)) {\n"
                    + body
                    + "  } else {\n"
                    + ret_stmt + "\n"
                    + "  }\n"
                    + lines[j - 1]
                )
                out.append(new_block)
                wrapped += 1
                i = j
                continue
        out.append(line)
        i += 1
    return "".join(out), wrapped


def main() -> int:
    if not PATH.is_file():
        print(f"::error::{PATH} not found")
        return 1
    src = PATH.read_text()
    if MARKER in src:
        print(f"{PATH}: iOS 17 compatibility already patched")
        return 0

    if "MTLCopyAllDevices()" not in src:
        print(f"::warning::{PATH}: MTLCopyAllDevices() not found")
    else:
        # Insert helper at top-level scope right before the first function using
        # MTLCopyAllDevices(), ensuring Foundation/Metal headers are already imported.
        idx = src.find("MTLCopyAllDevices()")
        func_ends = list(re.finditer(r"^\}[ \t]*\n", src[:idx], re.MULTILINE))
        if func_ends:
            insert_at = func_ends[-1].end()
        else:
            pp_lines = list(re.finditer(r"^#(?:import|include|endif)[^\n]*\n", src[:idx], re.MULTILINE))
            insert_at = pp_lines[-1].end() if pp_lines else 0
        src = src[:insert_at] + HELPER + src[insert_at:]
        src = src.replace("MTLCopyAllDevices()", "madeira_copy_all_devices()")
        # Restore the one inside our own helper
        src = src.replace("return madeira_copy_all_devices();", "return MTLCopyAllDevices();", 1)

    src, wrapped = wrap_residency_functions(src)
    # Upstream _MTLResidencySet_addAllocation has an unbraced @available check
    # followed by two statements, leaving addAllocation: unguarded on iOS 17.
    unbraced = (
        "  if (@available(iOS 18.0, macOS 15.0, *))\n"
        "    wmt_stale_check(params->arg, \"residency add\");   /* ml1156 */\n"
        "    [(id<MTLResidencySet>)params->handle addAllocation:(id<MTLAllocation>)params->arg];"
    )
    braced = (
        "  if (@available(iOS 18.0, macOS 15.0, *)) {\n"
        "    wmt_stale_check(params->arg, \"residency add\");   /* ml1156 */\n"
        "    [(id)params->handle addAllocation:(id<MTLAllocation>)params->arg];\n"
        "  }"
    )
    if unbraced in src:
        src = src.replace(unbraced, braced, 1)
    # Catch any remaining id<MTLResidencySet> type references (e.g. casts/structs)
    src = src.replace("id<MTLResidencySet>", "id")

    PATH.write_text(src)
    print(f"{PATH}: patched for iOS 17.0 (MTLCopyAllDevices fallback + {wrapped} ResidencySet function(s) guarded)")
    return 0


if __name__ == "__main__":
    sys.exit(main())

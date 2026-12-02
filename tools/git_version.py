# Pre-build script: stamp the firmware with the exact commit it was built from.
#
# PlatformIO ini values have no `!command` substitution -- an inline
# `-DPIPPI_BUILD=!git describe ...` compiles the literal '!git describe' into
# the binary (measured: the status string came out '0.1.0 (!git describe
# --tags --always --dirty)'). This is the documented recipe: run the command
# through env.Execute into a file, read it, append the define.
#
# `git describe --tags --always --dirty` names the tag this repo points at,
# or the short hash when the tree has moved past it (with -dirty once more
# when it has uncommitted edits). Meaningful because the firmware now has its
# own tag namespace, independent of any bridge.
import subprocess

# The hook runs as an SCons SConscript. Despite PlatformIO's exports="env"
# call, SCons 4.8.1 does not inject 'env' into the script's globals (measured:
# NameError with and without an explicit import) -- SCons' own Import() is
# the documented way to reach it.
Import("env")  # noqa: F821 -- injected by the SCons runtime

# env.Execute into $BUILD_DIR also failed: the build directory does not exist
# yet when a pre: hook runs, so the shell redirect dies and the stamp came out
# 'unknown' (measured). pio run executes from the project root, so a bare
# subprocess sees the right checkout.
try:
    stamp = subprocess.check_output(
        ["git", "describe", "--tags", "--always", "--dirty"], text=True
    ).strip()
except Exception:
    # No git, no commits, or a checkout git rejects: the release stamp in
    # version.h still answers "what is on this panel", which is the point.
    stamp = "unknown"

print("PIPPI_BUILD=" + stamp)
env.Append(CPPDEFINES=[("PIPPI_BUILD", '\\"%s\\"' % stamp)])

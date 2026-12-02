#!/usr/bin/env bash
#
# The release gate for the M5Stack firmware, and the only thing allowed to bump
# its version.
#
#   scripts/release.sh                      same as --check
#   scripts/release.sh --check              verify the tree, change nothing
#   scripts/release.sh --bump patch|minor|major
#                                          bump, check, commit, tag. Does not push.
#
# What is in here is only ever a check this repository needed. Every gate below
# corresponds to something that has actually been wrong on this project, and each
# one says so, because a gate nobody remembers why it exists is a gate somebody
# deletes. It builds nothing new and uploads nothing: putting a build on a panel is
# a human decision, since a bad build on a desk pet makes no sound.
#
# The bridge's gate lives in the pi-pippi repository. One version equality across
# the two is gone with the split: each repo tags on its own cadence, and the wire
# contract (REFERENCE.md, owned here) states the compatibility handshake instead.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."
ROOT=$PWD

# The two boards this tree builds for, named once: the gate that builds them and the gate
# that looks for capture hooks in their binaries have to agree on the names.
SHIPPING_ENVS=${SHIPPING_ENVS:-m5stack-core2 m5stick-s3}
SKIP_PIO=${SKIP_PIO:-0}
if [[ ${CI:-} == "true" ]]; then SKIP_PIO=1; fi   # CI builds firmware in its own job

fails=0
# The log of whichever step complained, which is the only one worth naming at the end.
# Listing every step's log turns a failure report into a search.
FAIL_LOGS=()
LOG=/dev/null
_step_logged=0
ok()  { printf '  ok    %s\n' "$1"; }
# A failure explains itself where it happened, in the output of the command that
# caused it -- a gate that says "pio run" and points at a log path is a gate that
# makes me run it again by hand. Once per step, because the second complaint from a
# step is never the interesting one.
bad() {
  printf '  FAIL  %s\n' "$1"; fails=$((fails + 1))
  if (( ! _step_logged )) && [[ $LOG != /dev/null && -s $LOG ]]; then
    tail -25 "$LOG" | sed 's/^/        /'; _step_logged=1
    FAIL_LOGS+=("$LOG")
  fi
}
step() {
  _step_logged=0
  if [[ $1 != done ]]; then printf '\n\033[1m%s\033[0m\n' "$1"; fi
  LOG=$(mktemp "${TMPDIR:-/tmp}/pippi-fw-release-XXXXXX"); KEEP_LOGS+=("$LOG")
}
run()  { printf '$ %s\n' "$*" >> "$LOG"; }

die() { printf '\033[31m%s\033[0m\n' "$1" >&2; exit 1; }

file_version() { sed -n 's/.*define PIPPI_VERSION "\(.*\)".*/\1/p' src/version.h; }

# Every key the firmware parses off the wire, and every field the reference
# documents. Both directions matter: an undocumented field is a promise the docs
# cannot keep, and a documented one the parser dropped is a bridge still sending it.
# This is the cross-repo contract: REFERENCE.md is owned here, where the parser
# lives, and the bridge vendors a copy its own gate checksums.
wire_docs()  { awk '/^\| Field/{f=1;next} f && !/^\|/{exit} f' REFERENCE.md | grep -oP '^\| `\K[a-z_]+' | sort -u; }
wire_parse() { grep -oP 'doc\["\K[a-z_]+' src/data.h | sort -u; }

check() {
  local t0; t0=$(date +%s)
  LOG=$(mktemp); KEEP_LOGS=("$LOG")

  step "Tree"
  local dirty
  dirty=$(git status --porcelain || true)
  if [[ -n $dirty ]]; then
    bad "working tree is not clean — a release is built from a commit, not a moment"
    echo "$dirty" | sed 's/^/        /'
  else
    ok "clean, on $(git rev-parse --abbrev-ref HEAD) at $(git rev-parse --short HEAD)"
  fi

  local fv; fv=$(file_version)

  step "Wire"
  local missing stale
  missing=$(comm -13 <(wire_docs) <(wire_parse))
  stale=$(comm -23 <(wire_docs) <(wire_parse))
  if [[ -z $missing && -z $stale ]]; then
    ok "$(wire_docs | wc -l | tr -d ' ') fields documented, and every one of them parsed"
  else
    [[ -n $missing ]] && { bad "parsed by the firmware, absent from REFERENCE.md: $(echo $missing | tr '\n' ' ')"; }
    [[ -n $stale   ]] && { bad "documented, no longer parsed: $(echo $stale | tr '\n' ' ')"; }
  fi

  step "Art"
  run "make_badges.py --verify"
  if python3 tools/make_badges.py --verify >> "$LOG" 2>&1; then
    ok "$(tail -1 "$LOG" | sed 's/^ *//')"
  else
    bad "provider art in src/provider_badges.cpp does not match what the tool builds"
  fi

  if [[ $SKIP_PIO != 1 ]]; then
    step "Firmware"
    # One build per board, each reported by name. The first version of this grepped the
    # summary table for '^m5(stack|ick)', which matched only m5stack-core2 — "m5stick-s3"
    # contains neither alternative — so the other board's result went unreported while the
    # gate printed what looked like a table of both.
    local env built flash shots
    for env in $SHIPPING_ENVS; do
      run "pio run -e $env"
      if pio run -e "$env" >> "$LOG" 2>&1; then
        built=$(awk -v e="$env" '$1 == e && $2 == "SUCCESS" { print $3 }' "$LOG" | tail -1)
        # tail, not -m1: the log holds one Flash line per board built into it so far, and
        # the one this line is about is the newest. Reading the first reported the Core2's
        # figure beside the StampS3's name -- both boards at 76.8%, which was true of one.
        flash=$(grep '^Flash:' "$LOG" | tail -1 | grep -oP '\d+\.\d+% \(used [0-9]+ bytes[^)]*\)' || true)
        if [[ -z $built ]]; then
          bad "$env finished without saying SUCCESS — its summary line is not what this gate reads"
        else
          ok "$env built in $built$( [[ -n $flash ]] && echo ", flash $flash" )"
        fi
      else
        bad "$env does not build"
      fi
      # The readback ships in the same binary the gate just built, so every visual
      # claim about a release can be photographed on the release itself. This asserts
      # the hooks are PRESENT: their absence means capture.cpp went back behind
      # -DPIPPI_CAPTURE, and the firmware under test would again be a different
      # program from the one on the desk. (The [lamp] flip probe stays behind that
      # flag — it is a log line, not a capability.)
      shots=$(strings ".pio/build/$env/firmware.bin" | grep -c '\[shot\]' || true)
      if [[ $shots == 0 ]]; then
        bad "$env firmware has no capture hooks — {\"cmd\":\"shot\"} belongs in the shipping build, see src/capture.h"
      fi
      # The stamp the panel reports as status `build` has to be the real one:
      # an ini `!cmd` never substituted (it compiled the literal '!git describe'
      # into the binary), and a hook that silently failed would ship 'unknown'.
      # The combined string is '0.1.0 (<describe>)' -- the parens hold the
      # commit, not the version, so match the version's opening paren and
      # reject the two known failure shapes: 'unknown' from a failed hook and
      # the literal '!git describe' an ini substitution never performed.
      # grep -q on a pipe is the trap: it exits at the first match, `strings`
      # dies of SIGPIPE, and `set -o pipefail` makes the whole pipeline fail
      # even though the string is right there (measured: 'carries no build
      # stamp' while grep -q found it by hand). grep -c reads to the end.
      stamps=$(strings ".pio/build/$env/firmware.bin" | grep -c "^$fv (" || true)
      badstamps=$(strings ".pio/build/$env/firmware.bin" | grep -cE "^$fv \((unknown|!git)" || true)
      if [[ $stamps == 0 || $badstamps != 0 ]]; then
        bad "$env carries no build stamp for version $fv — tools/git_version.py did not run"
      fi
    done
    # An `&&` here would be a landmine: under `set -e` a failing test at the end of a
    # statement exits the script, so the one run that needed the summary printed would
    # have had no summary. An if statement fails loudly instead.
    if [[ $fails -eq 0 ]]; then ok "every shipping binary can be photographed"; fi
  else
    printf '\n\033[1mFirmware\033[0m\n  skipped (SKIP_PIO)\n'
  fi

  step done
  local secs=$(( $(date +%s) - t0 ))
  if (( fails )); then
    printf '\033[31m%d gate(s) failed\033[0m in %ss\n' "$fails" "$secs"
    if [[ ${#FAIL_LOGS[@]} -gt 0 ]]; then
    printf 'logs: %s\n' "${FAIL_LOGS[*]}"
  fi
    return 1
  fi
  rm -f "${KEEP_LOGS[@]}"
  printf 'ok  every gate. %s is releasable (%ss)\n' "$fv" "$secs"
}

bump() {
  local part=$1
  [[ -n $(git status --porcelain || true) ]] \
    && die "working tree is not clean — bump nothing that is not committed"
  local before after
  before=$(file_version)
  after=$(node -e '
    const [maj, min, pat] = process.argv[1].split(".").map(Number);
    const p = process.argv[2];
    console.log([p=="major"?maj+1:maj, p=="major"||p=="minor"?0:min, p=="patch"||p=="major"?0:pat+1].join("."));
  ' "$before" "$part") || die "usage: --bump patch|minor|major"

  sed -i "s/^#define PIPPI_VERSION \".*\"/#define PIPPI_VERSION \"$after\"/" src/version.h

  echo "version $before -> $after, checking before committing..."
  if ! check; then
    sed -i "s/^#define PIPPI_VERSION \".*\"/#define PIPPI_VERSION \"$before\"/" src/version.h
    die "release $after did not pass its own gate; firmware stamp restored to $before"
  fi

  git add src/version.h
  git commit -q -m "chore(release): v$after

The panel reports this stamp on its boot line and in {\"cmd\":\"status\"}; a
git-describe build stamp names the exact commit beneath it. Bumped here, on this
repository's own cadence -- the bridge versions itself in pi-pippi, and the wire
contract in REFERENCE.md carries the compatibility handshake instead of an
equality gate."
  git tag "v$after"
  echo
  echo "committed and tagged v$after. Nothing was pushed, and nothing was flashed."
  echo "  git push && git push --tags"
  echo "  pio run -e m5stack-core2 -t upload    # a panel is upgraded by hand, on a desk"
}

case ${1:---check} in
  --check)         check ;;
  --bump)          bump "${2:-patch}" ;;
  -h|--help)       sed -n '2,20p' "${BASH_SOURCE[0]}" | sed 's/^# \{0,1\}//' ;;
  *)               die "unknown option: $1 (try --help)" ;;
esac

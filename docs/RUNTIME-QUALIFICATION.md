# Reproducing a Wine stack qualification

Use this procedure when proposing a change to the bundled Wine catalog.
For day-to-day runner selection, see [Wine runners and local recovery](COMPATIBILITY.md#wine-runners-and-local-recovery).

## Reference stack and recorded measurements

On 2026-11-18 the bundled catalog (`logos_desktop/assets/runtime-stacks.json`)
at controller base `743fc887de960357b0a33703c002e047ed7ca764` was extended
for the stable Logos 55.0.0.0362 feed target. The candidate catalog SHA-256 is
`c2a92d96bf92046a5c1a12173dc8e26dd7cf110f6a118b20d7df1fee5c997718`.
The baseline is `logos-55.0-mmtrt-11.0-candidate` revision 1. It pairs the
mmtrt stable 11.0 x86_64 AppImage (asset 697401628) with `logos-wpf-candidate`
revision 1 for Logos 55.0.0.0362. The catalog pins both dependency downloads,
the required host facts, settings and expected companion outputs.

The upstream stable release metadata matched the catalog. Reading the entire
AppImage, ICU archive and winetricks script from their catalog URLs reproduced
all three sizes and SHA-256 hashes. To repeat, download each file to a fresh
directory and compare `wc -c` and `sha256sum` with its catalog entry before use.
Fresh installation passed on CachyOS/KDE Wayland and Ubuntu 24.04.5/GNOME
Wayland with wheel SHA-256
`9856b7b75d36ecca17a6d8931edfcae2a95d95e4d8cd8d9dcf13c0f70edac0be`.
It was built from the base above with functional diff SHA-256
`d6f73c92bd5ef9e9dd3e4bbdee0ff89a84e2455d4ce8b4c52850c550d0c1fe50`.
Both installed executables reported 55.0.0.362 and all five recipe settings
matched after setup. Sign-in returned to both independent originals. Library
filtering and local resource opening worked on each. Both installations
received the other installation's four synthetic baseline documents.

In the Ubuntu guest, after one warm-up, the same Library filter took 0.710
to 0.748 seconds from final input to verified results (median 0.731 seconds,
three repeats including OCR overhead). At those checkpoints Logos PSS ranged
from 1,275,474 to 1,276,060 KiB and wineserver PSS from 25,004 to 25,008 KiB.
These are selected-process observations of this workload on this guest.

A fresh KDE installation used the same stack with F2 wheel SHA-256
`409f24e2498bab90f2a3ac908edaac8339c38b36f0ac1fdc620a0a853b4893b0`
and functional diff SHA-256
`6ccf24556b5954c5f98c339d2da6a0b73a63cdfd0d25aa4164f5ce8ec318bebe`.
Three warm Library filter repeats took 0.669 to 0.686 seconds (median 0.676)
including OCR. Logos PSS ranged from 1,535,611 to 1,539,749 KiB and
wineserver PSS was 24,463 KiB each time. These measurements describe one
workload per host and do not rank the desktops or controller versions.

On a fresh Ubuntu F2 installation at 1440 by 900 and scale 1, the same
Library filter took 0.754 to 0.936 seconds (median 0.824). Logos PSS at
the result checkpoints ranged from 1,498,506 to 1,500,535 KiB. In a
separate warm scroll check, three downward wheel events changed the resource
region after 42.2 to 63.1 ms (median 62.6 ms, three repeats with 20 ms
polling). Scrolling back restored the starting pixels on every repeat.

In a new run, use the catalog packaged with the wheel under evaluation.
Install the [private display prerequisites](COMPATIBILITY.md#wine-runners-and-local-recovery)
and wait for confirmed trial shutdown before applying a runtime.

## Run once per reference environment

1. Use an independent licensed disposable installation on CachyOS/KDE Wayland
   and another on Ubuntu/GNOME Wayland. Isolate HOME, XDG state, controller,
   browser and recovery storage. Confirm capacity for full copies. Verify
   account suitability and permission to create, edit, delete and clean up a
   uniquely named synthetic set on the server. Keep its identifiers private.
2. Install a wheel built from the bound functional source. Record commit, diff
   hash if dirty, wheel hash, installed catalog hash, stack and recipe revisions,
   verified runner and dependency hashes, Wine and wineserver probe outputs,
   installed product build, architecture and Arial availability. Record OS
   release, kernel, compositor, session, graphics driver, scale and VM resources.
   Stop on an identity mismatch.
3. In a fresh prefix use the selected stack, have the operator sign in and time
   a bounded download and index through completion. Confirm Library, a resource
   and a search hit. Save a synthetic note and verify it after a normal restart.
   Record elapsed time and content size without titles. Seed separate synthetic
   objects for the online and offline edit and delete cases. Verify their initial
   remote states through the authorized observer, then close the source normally.
4. Use a separate licensed offline trial copy via the controller. Compare source
   fingerprints before and after. Confirm network, host files, session bus and
   browser launch are denied with harmless fixture probes inside the boundary.
   Open the same local resource, search a fixed term, type a synthetic marker,
   scroll a fixed distance, reopen a panel and reactivate its window. Restart
   the copy and verify the marker persists.
5. Apply after a successful trial without changing the disposable source
   between the trial fingerprint and creation of the recovery point. After
   apply exercise create, edit and delete online, confirming each result through
   a separate authorized observer. Then disconnect the fixture, repeat the three
   operations on distinct synthetic objects and confirm the server still has
   its prior state. Close normally. Keep the fixture disconnected during return.
6. Return to the original path. Check the old selection and contents, preserved
   newer generation and ordinary launch refusal. Inspect restored and retained
   copies separately offline. Check all six cases against their expected local
   states through restart. Export synthetic text from the retained copy in
   Logos to `C:\M4Export`, copy the TXT through the controller to a separate
   folder and compare its bytes. Confirm source and point fingerprints remain
   unchanged across inspection.
7. Check the guard before resume. After reviewing retained work, use **Resume
   online** explicitly, reconnect only the restored fixture and observe its
   first online launch, sync and restart. Compare the six local and remote
   outcomes with the before-return observations. Local return does not undo
   server changes. Record conflicts or unknown outcomes. Require demonstrated
   safe resumption. Clean up only the recorded remote objects within scope and
   verify the outcome through the observer.

## Comparable measurements and result record

On each host fix the resource, query, settings, scale and indexing state. Use
one warm-up and at least three measured repeats per workload. Separate cold
startup from warm restart. Time launch to usable Library and search submission
to settled results with a monotonic clock. Count missing characters and measure
key-to-visible and scroll-to-visible delays from a fixed-rate synthetic screen
recording. Record frame interval and visible stalls. Keep recordings private.

Identify fixture-owned controller, Wine server, Logos, renderer and indexer
processes by role and process start time. Read `Pss:` from each selected PID's
`/proc/PID/smaps_rollup` in KiB at the same idle and active checkpoints.
Sample process CPU time over each measured window and record the wall duration.
Record missing or exited roles. Report individual repeats, median and range,
per-role PSS and sampled totals. Preserve host-specific variation.

Publish only sanitized identities, synthetic case labels, outcomes and numeric
measurements. Promote only after one
identical stack passes both environments. Bind the functional source that ran,
the reviewed evidence-only diff and the final installed catalog hash.

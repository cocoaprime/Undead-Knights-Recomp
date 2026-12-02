# Local Nakagawa runtime corrections

The dependency stays pinned to the revision in `nakagawa.lock.json`. These
focused patches are the maintained source of local corrections; `.cache/source`
is derived. `tools/recomp.py` applies them before using the framework. The patch
loader accepts only the exact upstream file or the exact reviewed result. It
refuses unknown local changes, altered patches and escaping paths.

`ge-dxt-colours.patch` corrects the red/blue endpoint order for DXT1, DXT3 and
DXT5 textures in the shared production sampler. DXT endpoints put red in bits
15:11 and blue in 4:0; direct PSP 5650 textures use the opposite order. The
uncompressed formats and final display channel conversion are unchanged.
`vram-dxt-fixture.patch` encodes the upstream synthetic red DXT fixtures in that
format, retaining their expected red PNG output.

The format was checked against [PPSSPP v1.20.4's texture decoder](https://github.com/hrydgard/ppsspp/blob/v1.20.4/GPU/Common/TextureDecoder.cpp#L562-L582).
The correction uses the existing Nakagawa unpacker with the two output channels
exchanged only for DXT endpoints. It does not import another renderer or assert
full DXT/hardware parity. Existing source licences/notices are preserved.

`tests/test_texture_decode.py` compiles the production sampler through Nakagawa's
VRAM decoder, using synthetic inputs. It checks both endpoints, interpolation,
DXT transparency/alpha, and unchanged direct PSP formats. The original decoder
failed six format subcases; the corrected decoder passes all five test methods.

After changing a runtime patch, rebuild the package with
`python tools/recomp.py bringup`. The launcher refuses a package whose runtime
source digest differs, so changing only the cached source cannot silently run
an old executable. The DXT correction addresses colours; the following GPU
correction separately addresses the measured slowdown.

`gpu-constant-lod.patch` repairs the measured full-screen software fallback.
When a draw selects constant nonpositive LOD, only texture level zero can be
sampled. If its minification/magnification filters agree, invalid higher mip
sizes are irrelevant. That case uses a one-level GPU texture instead of
rasterizing the full effect on the CPU. Valid mip chains keep their existing
path; automatic/positive LOD and different-filter cases retain the prior checks.
Guest registers, time, frame caps and generated game C are unchanged.

`gpu-mip-regression.patch` adds production GPU/software comparisons for constant
zero/negative LOD, linear sampling and different-filter fallback, while retaining
positive/automatic invalid-chain fallback tests. Run the coherence executable
with `--authentic --scale 1 --case mip-levels`; `mip-lod` also runs at scales 2
and 4. Captured-frame before/after replays are private diagnostic evidence, not
proof of stable full-game FPS. GPU filtering can differ slightly from software
in colour rounding; the observed image differences and all attempted paths
are retained in the private investigation review.

The same `ge-dxt-colours.patch` now also contains an exact decode optimization
for linear CLUT16/CLUT32 textures. Rows are copied through the existing checked,
coherence-aware guest-memory helpers (including non-contiguous VRAM mirrors),
and a small per-call palette is expanded with the stock CLUT lookup. Shift,
mask, start and palette format semantics are preserved; other layouts and
statistics/CLI decoding retain their sampler paths. No guest or audio clock
changes. The private busy-frame replay improves from roughly 10.9 ms to 5.6 ms,
with identical output pixels. This is renderer headroom, not native120 support.

`gpu-mip-regression.patch` also adds `--case clut-wide-decode`, included in the
full default suite: 2,880 scalar/reference comparisons covering wide indices,
all four palette formats, shift/mask/start extremes, padded rows, both VRAM
mirrors, a cross-view rectangle and base/mip levels. Run the affected mirror,
depth, palette, cache/coherence and mip regression cases after changing it.

`data-rewrite.patch` adds an explicit local data-correction input to the existing
stock-hash-checked file descriptor path. All four `SR_DATA_REWRITE_*` inputs must
be supplied together. The runtime checks the replacement's hash/size before
registering it, then checks the original file's hash when it opens. Missing or
changed bytes stop the run. The original files are never edited. Registration
and actual first use have separate boot events; absent inputs keep the stock
path. This does not change guest instructions, clocks or audio playback rates.
`data-rewrite-registry.patch` declares those inputs;
`data-rewrite-regression.patch` exercises real production guest open/read through
the existing HLE harness, hash refusals and unchanged paths. Use
`hle_thread_selftest.exe --data-rewrite` with no inherited `SR_MEMSTICK`: the
upstream fixture calculates one host path before setting its scratch root.

The project wrapper uses this mechanism for its narration-only cadence repair.
`tools/narration_sync.py` transforms the user's original packed archive locally,
preserving file size, offsets and every other resource. Private original/script
identities stay under local/; generated payloads stay under build/. No retail
script or data is embedded in these maintained patches. The original title's
unchanged decoder also decoded the generated packed script byte-for-byte in an
offline local harness. That harness is analysis evidence, not gameplay acceptance.

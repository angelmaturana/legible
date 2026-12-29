# Legible image optimiser

`legible/images.py` is a small, format-aware optimiser for the project's static assets. It is invoked automatically while `build.py` copies `src/static/` into `dist/`.

## Contract

The optimiser is deliberately lossless and conservative:

- It recursively scans `src/static/`.
- It processes `.png`, `.jpg`, `.jpeg`, `.webp` and `.svg` only.
- It preserves each file's name, extension, format, dimensions, pixel data, alpha channel and embedded metadata.
- It never edits `src/`; only a smaller, validated result is written to the corresponding path in `dist/`.
- Symbolic links anywhere inside `src/static/` are rejected by the build and standalone tree optimiser rather than followed outside the project.
- It never resizes, converts formats, flattens transparency, removes metadata, changes JPEG quality or calls an external executable.
- A malformed file, signature/extension mismatch, unsupported image variant or safety-limit breach is copied byte-for-byte and reported as skipped.
- Candidates that are not smaller are discarded.

`favicon.ico`, GIF, AVIF and all other non-target formats are copied unchanged. SVG is a supported target format and receives conservative XML whitespace compaction.

## Dependencies

There are no third-party dependencies. The implementation uses Python's standard library only. `zlib` is used for the DEFLATE stream required by PNG, and `xml.etree.ElementTree` validates SVG XML; the PNG parser, CRC validation, scanline filters, filter scoring and chunk rebuilding are implemented by Legible itself. No Pillow, NumPy, OpenCV, pyvips, ImageMagick, `jpegtran`, command-line codec or network service is used.

## What the optimiser does by format

### PNG

PNG receives the only full image-data recompression currently available without an external codec:

1. Parse the PNG signature and all chunks; validate every chunk CRC and the IDAT layout.
2. Read IHDR and validate dimensions, colour type, bit depth, compression/filter method and interlace mode.
3. Inflate IDAT using the expected scanline size as a safety bound.
4. Reconstruct the original rows from PNG filters (None, Sub, Up, Average and Paeth).
5. Support all standard PNG colour types and supported bit depths, including packed 1/2/4-bit pixels, 16-bit channels and Adam7 interlacing.
6. Score the five PNG filters for every row and choose the least expensive residual representation.
7. Compress both the original and selected-filter streams using level 9 and several zlib strategies; keep the smallest candidate.
8. Rebuild only IDAT chunks and recalculate their CRCs. For compressed ancillary metadata (`iCCP`, `zTXt` and compressed `iTXt`), recompress the metadata stream with the same uncompressed bytes and replace it only when smaller; all other ancillary chunks remain byte-for-byte unchanged.

The optimiser compares the complete rebuilt PNG with the source and publishes it only when smaller. No pixel values are changed; the scanline reconstruction tests verify that before/after rows are identical.

### SVG

SVG receives conservative, dependency-free XML compaction. Legible first validates that the document is well-formed UTF-8 SVG in the standard SVG namespace (or a legacy namespace-free `<svg>` root), and refuses documents with a DTD or entity declarations. It then removes indentation-only XML text nodes between structural elements. It deliberately preserves all attributes and their values, path geometry, numeric precision, CSS and scripts, comments (including possible licence notices), namespaces, metadata, CDATA, inherited `xml:space="preserve"`, and all text-bearing contexts such as `<text>`, `<tspan>`, `<textPath>`, `<title>`, `<desc>`, `<style>`, `<script>` and `<foreignObject>`. The compacted candidate is parsed again and is written only if it is smaller. Malformed, non-UTF-8, DTD-based or otherwise unsupported SVG is copied unchanged and reported as skipped. This is XML whitespace compaction, not a path optimiser or SVG renderer.

### JPEG / JPG

JPEG is already entropy-compressed. Without a JPEG encoder, safely reducing the actual coefficient bitstream requires a full Huffman decode/re-encode implementation; reducing quantisation quality would be lossy. Legible therefore does not re-encode JPEG pixels.

It parses marker and scan boundaries and can remove duplicate active quantisation (`DQT`) and Huffman (`DHT`) table definitions, plus bytes after the EOI marker. All image scans, quantisation values, ICC profiles, EXIF orientation and other metadata are preserved. If there are no redundant tables or trailing bytes, the file remains byte-for-byte unchanged.

### WebP

WebP's VP8/VP8L payloads also require a WebP codec for actual image-data recompression. Legible does not attempt to decode or re-encode them. It validates RIFF size and chunk boundaries and trims only bytes outside the declared RIFF container. All image, animation, ICC, EXIF, XMP and unknown chunks inside the container remain untouched. A valid compact WebP will normally remain byte-for-byte unchanged.

## Build integration and reporting

The build sends eligible static files through the same optimiser used by the standalone command. `--no-validate` does not disable image optimisation. Source assets are read-only and optimised image writes are atomic. The standalone `optimize_tree()` command builds a staging mirror and replaces its destination only after a successful copy, so it removes stale output files and preserves the previous destination if processing fails.

The build report displays the exact byte size of the complete `dist/` tree (including non-optimised assets such as the ICO favicon), plus a separate optimisation report and a tracked content-size breakdown for generated HTML, CSS and eligible image formats. It displays:

- eligible images scanned (`.png`, `.jpg`, `.jpeg`, `.webp` and `.svg`);
- images optimised, unchanged and skipped;
- total eligible image bytes before and after;
- skipped-file path and reason.

The report is descriptive. A zero-byte saving for JPEG/WebP is an honest result, not a failed build; it means no safe structural redundancy existed to remove.

## Run directly

To inspect a copy without touching the source assets:

```bash
python3 -B legible/images.py --source src/static --out /tmp/legible-static-optimised
```

`--out` is required deliberately: the standalone command replaces its destination with a clean mirror of the static tree. Requiring an explicit destination prevents an accidental no-argument run from replacing a built `dist/` site with static files only. The source and output directories must not overlap. The regular build runs the optimiser automatically:

```bash
python3 legible/check_site.py --readiness --minify --strict
```

## Compact the PNGs once

Finding the best form of a PNG takes several seconds per 1200×630 image. A site with many of them can do it once instead of in every build:

```bash
python3 -B legible/compact_images.py            # rewrite the new PNGs of src/static/ and record them
python3 -B legible/compact_images.py --check    # only list the ones that are missing; exits 1 if any
```

This command, and only this one, changes files of `src/static/`: each PNG becomes the file that the build would publish, with the same pixels. It records their SHA-256 in `src/data/compact-images.json`, which is committed with the images. The build copies a recorded PNG as it is, also on a host that starts from a clean clone. A new or changed image is not in the record, so the build optimises it as always. Without the record nothing changes.

## Tests

```bash
python3 -B -m unittest tests.test_images tests.test_compact_images
```

Tests cover PNG CRCs, row-filter equivalence, Adam7, multiple bit depths/colour types, JPEG table de-duplication, WebP RIFF boundaries, SVG text/comment/attribute preservation and safe rejection of DTD/malformed XML, unsupported/corrupt files, recursive folder processing, source immutability and integration with `build.py`.

## Known limitation

This version intentionally chooses quality and format integrity over artificial savings. PNG can usually be recompressed losslessly. JPEG and WebP often cannot be made materially smaller without either (a) a proper encoder or (b) changing their compressed image data, which risks quality loss. Neither is silently introduced here. A future codec-based optimisation would require an explicit architectural decision and dependency/quality policy.

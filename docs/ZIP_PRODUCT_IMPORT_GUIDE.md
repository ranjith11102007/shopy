# SHOPY — Universal ZIP Product & Image Import

A single, reusable admin page imports categories, products and product images together.

**Import URL:** `/admin/products/product/import-zip/`

It is also linked from **Admin → Products → Import products from ZIP** (next to the existing CSV Import/Export buttons).

Existing CSV import/export keeps working unchanged.

## ZIP structure

```
shop-import.zip
├── categories.csv        (optional — omit when no categories need creating/updating)
├── products.csv          (required)
└── images/               (optional — any folder name, nested folders allowed)
    ├── any-name.jpg
    └── subfolder/other-name.webp
```

- Category names, product names, slugs and image filenames are **never hardcoded**. Use whatever names you want.
- The `image_url` column in `products.csv` decides which image belongs to which product.
- `image_url` can be a **relative path inside the ZIP** (`images/photo.png`) or an **HTTPS URL** (`https://.../photo.jpg`).
- Relative paths are normalized before matching: `./` prefixes, backslashes, URL escaping, letter case and extra folder depth are handled.

## CSV formats

`categories.csv`

```csv
name,slug
Electronics,electronics
Home & Living,
```

`products.csv`

```csv
name,price,description,stock_quantity,category,slug,image_url
Wireless Mouse,25.00,"A compact mouse",5,Electronics,wireless-mouse,images/mouse.png
Ceramic Mug,12.50,"A handmade mug",10,Home & Living,,images/mug.jpg
```

Rules:

- All seven headers are required (values may be blank where allowed).
- `price`: valid number greater than zero.
- `stock_quantity`: non-negative whole number.
- `slug`: leave blank to auto-generate from the name.
- `category`: must already exist or be created in `categories.csv` in the same ZIP.
- `image_url`: blank, a relative ZIP path, or an HTTPS URL. JPG/JPEG/PNG/WebP only.
- Blank `image_url` on an update **preserves the current image**.
- A missing or invalid image is **reported for that product** but does not discard the product row.

## How products are matched

- Products are matched by the unique `slug` first — this is the stable identifier.
- A new product can be created with a blank slug (auto-generated).
- If a slug is blank, a single exact name match is updated safely. If several products share the name, the row is reported for you to add a slug — it is never silently overwritten.
- Products/categories absent from a new ZIP are **never deleted**.
- `categories.csv` reuses categories by exact name (case-insensitive fallback) so re-imports do not create duplicates.

## How images are matched (in order)

1. Exact normalized relative path (case-insensitive, separators and `./` normalized).
2. Suffix match — the CSV path is the tail of a deeper ZIP path (e.g. CSV `images/a.png`, ZIP `uploads/2026/images/a.png`).
3. Basename match — only when the filename is unique in the ZIP.

If several ZIP files share the same basename, use the full relative path in `image_url`. macOS archive noise (`__MACOSX`, `.DS_Store`, `._` files) is ignored and cannot block an import.

## Workflow and summary

1. **Validate and preview** — the ZIP is parsed in memory; nothing is written to the database. You see counts, warnings and errors.
2. **Import now** — confirmed imports run per-row in database transactions; image failures are isolated to the image only.
3. An **import summary** shows:

   - Products created / updated / skipped / failed
   - **Images saved** — new products that received an image
   - **Images replaced** — existing products whose image was explicitly replaced
   - **Images skipped** — rows with a blank `image_url` (existing image preserved)
   - **Images failed** — image was missing, invalid or could not be stored

   An image is counted as saved/replaced only after storage confirms the file and the `ImageField` has been updated. Errors name the affected product and image path.

## Images and storage

- Local images are read directly from the ZIP (never extracted to disk) and validated with Pillow before saving.
- HTTPS images are downloaded with timeouts, redirect validation, size limits and public-host checks (private/internal addresses are rejected).
- Saved filenames are slug + random suffix to avoid collisions; no temporary filesystem path is ever stored in the database.
- Images are written through the product `ImageField` using Django's configured storage backend. In production, set the existing B2/S3-compatible media environment variables in Render so images persist; the importer does not rely on Render's temporary filesystem.
- Replaced images are removed from the same storage backend only after the database change commits.

## Limits

- ZIP upload: 25 MB
- Max ZIP entries: 250
- Max total uncompressed: 100 MB; max single entry: 10 MB
- Compression ratio guard, path-traversal guard, symlink guard and encrypted-entry rejection are applied.

## Production environment variables

No new variables are required for this feature. Reuse the existing media/storage configuration used by normal product image uploads (the same `ImageField` storage backend). Ensure these are set in Render when B2/S3 media is used, as documented in `docs/RENDER_ENVIRONMENT_VARIABLES.md`.

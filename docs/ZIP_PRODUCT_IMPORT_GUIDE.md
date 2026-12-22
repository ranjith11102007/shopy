# SHOPY — Universal ZIP Product & Image Import

A single, reusable admin page imports categories, products and product images together.

**Import URL:** `/admin/products/product/import-zip/`

It is also linked from **Admin → Products → Import products from ZIP** (next to the existing CSV Import/Export buttons).

Existing CSV import/export keeps working unchanged.

## ZIP structure

```
shop-import.zip
├── categories.csv        (optional — omit when no categories need creating)
├── products.csv          (required)
└── images/               (optional — any folder name, nested folders allowed)
    ├── image1.jpg
    ├── image2.png
    └── subfolder/image10.webp
```

- Category names, product names, slugs and image filenames are **never hardcoded**. Use whatever names you want.
- There is no fixed product count or fixed image folder name.
- You can leave `image_url` blank for every product and let SHOPY assign images automatically in CSV order.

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
Ceramic Mug,12.50,"A handmade mug",10,Home & Living,,
Desk Lamp,18.00,"A bright lamp",7,Home & Living,,
```

Rules:

- All seven headers are required (values may be blank where allowed).
- `price`: valid number greater than zero.
- `stock_quantity`: non-negative whole number.
- `slug`: leave blank to auto-generate from the name.
- `category`: must already exist or be created in `categories.csv` in the same ZIP.
- `image_url`: blank, a relative ZIP path, or an HTTPS URL. JPG/JPEG/PNG/WebP only.
- A missing or invalid image is **reported for that product** but does not discard the product row.

## Automatic one-to-one image assignment

Image assignment uses this priority:

1. **Explicit `image_url`** — if it contains a valid ZIP path or HTTPS URL, that image is used.
2. **Blank `image_url`** — the next available image is assigned automatically.
3. If no image is available, the new product still imports without an image.

Images are collected from the whole ZIP (any folder, nested folders included) and sorted **naturally and deterministically**: `image1`, `image2`, `image10` — not alphabetical `image1`, `image10`, `image2`. The full relative path is the tie-breaker, so the order is identical on every import.

Explicit references are **reserved before** automatic assignment. This means an image named in `image_url` is never silently handed to another product. An image is assigned to at most one product automatically; two products may deliberately reference the same image if both `image_url` cells name it.

Extra images are fine — they are listed as **unused** in the summary. Extra products are fine too — products without an available image import normally.

## Add-only product and category handling

- Imports are **add-only**: existing products, their fields and their images are never updated, overwritten or deleted.
- Rows whose product name already exists (case-insensitive) are **skipped**, so repeated imports never create accidental duplicate products or replace images.
- Genuinely new products use their requested `slug`; if that slug already exists, a unique suffix is generated automatically (`product-name-2`, `product-name-3`, ...). A blank `slug` is generated from the product name.
- Products/categories absent from a ZIP are **never deleted**.
- Existing categories are **reused** by exact name (case-insensitive fallback); new ones are created from `categories.csv`.

## Explicit image path matching (in order)

1. Exact normalized relative path (case-insensitive, separators and `./` normalized).
2. Suffix match — the CSV path is the tail of a deeper ZIP path (e.g. CSV `images/a.png`, ZIP `uploads/2026/images/a.png`).
3. Basename match — only when the filename is unique in the ZIP.

If several ZIP files share the same basename, use the full relative path in `image_url`. macOS archive noise (`__MACOSX`, `.DS_Store`, `._` files) is ignored and cannot block an import.

## Workflow and summary

1. **Validate and preview** — the ZIP is parsed in memory; nothing is written to the database. The preview shows the exact image each product will receive.
2. **Import now** — confirmed imports run per-row in database transactions; image failures are isolated to the image only.
3. An **import summary** shows:

   - **Categories created** / **Categories reused**
   - **Products added** / **Products skipped** / **Products failed**
   - **Images saved** — new products that received an image
   - **Images failed** — image was missing, invalid or could not be stored
   - **Images unused** — valid ZIP images that were not attached to any product (names are listed)
   - **Existing products preserved** — pre-existing products verified unchanged (fields and stored image)

   An image is counted as saved only after storage confirms the file and the `ImageField` has been updated. Errors name the affected product and image path.

## Images and storage

- Local images are read directly from the ZIP (never extracted to disk) and validated with Pillow before saving.
- HTTPS images are downloaded with timeouts, redirect validation, size limits and public-host checks (private/internal addresses are rejected).
- Saved filenames are slug + random suffix under `products/` to avoid collisions; no temporary filesystem path is ever stored in the database.
- Images are written through the product `ImageField` using Django's configured storage backend. In production, set the existing B2/S3-compatible media environment variables in Render so images persist; the importer does not rely on Render's temporary filesystem.
- Existing images are untouched; no stored file is ever deleted by a ZIP import.

## Limits

- ZIP upload: 25 MB
- Max ZIP entries: 250
- Max total uncompressed: 100 MB; max single entry: 10 MB
- Compression ratio guard, path-traversal guard, symlink guard and encrypted-entry rejection are applied.

## Production environment variables

No new variables are required for this feature. Reuse the existing media/storage configuration used by normal product image uploads (the same `ImageField` storage backend). Ensure these are set in Render when B2/S3 media is used, as documented in `docs/RENDER_ENVIRONMENT_VARIABLES.md`.

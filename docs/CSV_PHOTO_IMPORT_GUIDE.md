# CSV product import with images

## CSV format

Use this CSV format in Admin -> Products -> Import:

```csv
name,price,description,stock_quantity,category,slug,image_url
Handcrafted Leather Wallet,25.00,"A genuine leather wallet with stitching details",5,Fashion,,https://example.com/images/wallet.jpg
Wooden Bowl,15.00,"Handcrafted wooden bowl for daily use",8,Kitchen,,https://example.com/images/bowl.png
Ceramic Mug,12.00,"Ceramic mug with SHOPY logo",12,Home & Living,,https://example.com/images/mug.webp
```

Rules:
- `image_url` is optional. Leave it blank to import the product without changing/adding a photo.
- URLs must be public `http://` or `https://` links directly to a JPEG, PNG, or WebP image.
- Image max size: 5 MB. Max dimensions: 8000 pixels on either side.
- The URL is not stored as a secret; the image file is downloaded and saved through SHOPY's configured storage (B2/S3 in production).
- Products are matched/updated by exact product `name`. New names create new products.
- `category` is matched by category name. Import categories first if the category does not exist.
- `slug` can be blank; SHOPY generates a unique slug automatically.

## Steps

1. Admin -> Categories -> Import `categories.csv` (first time only).
2. Admin -> Products -> Import your products CSV.
3. Preview the import and confirm there are no row errors.
4. Confirm the import. Images are downloaded only on the real import, not during preview.
5. Check the shop/category pages to verify photos appear.

## Notes

- CSV files cannot contain the actual photo files. `image_url` requires a public image link.
- If you only have local images, upload them manually on each product in Admin, or host the images temporarily on a public file URL before importing.
- Re-importing a product with the same name updates it. If `image_url` is provided, the product image is replaced with the newly downloaded image.

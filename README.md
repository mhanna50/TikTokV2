# TikTok Shop video pipeline

This helps you pick a product, then (once finished) makes one 8-second video for you to review. It never opens TikTok and never posts. You do that yourself.

**Ready now:** product research, approval and free editing previews. **Still to come:** making a real video.

## Set up once (Mac)

You need Python 3.9 or newer, and ffmpeg (`brew install ffmpeg`). In Terminal, inside this folder:

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
```

Open `.env` in a text editor and paste in your OpenAI, HeyGen and Nexscope keys. Never share that file.

Each time you open a new Terminal window, go to this folder and run `source .venv/bin/activate` first.

## Check that everything works

```bash
python -m pipeline preflight
```

This is free. Every line should say PASS.

## Find products

```bash
python -m pipeline research
```

This looks up your brands and a few new ones on Nexscope, scores the products and writes a shortlist of up to 12 (6 from big brands, 6 from small ones), also saved in the `research` folder. It can take 30 minutes or more. If it stops, run it again the same week: finished lookups are not paid for twice.

It stops at $1.00 a week (`weekly_limit_usd` in `config.yaml`). Listing photos are saved in `inbox/<product id>/found`.

To score your own list instead, run `python -m pipeline research --manual`. The first time, this makes an empty sheet at `inbox/products.csv`. Fill in one product per row and run it again.

- `category` is `womens_shoes`, `handbags` or `bedding`.
- `brand_size` is `big` or `small`. You only need it for brands not already in `brands.yaml`.
- `visual` is your 0 to 10 rating of how well the product shows on camera.
- Dates look like `2026-12-31`.
- Leave anything you don't know blank. It scores 0 and is flagged, never guessed.

## Collect more product photos

```bash
python -m pipeline photos PRODUCT_ID https://the-brands-own-site.com/products/the-product
```

This saves up to 12 photos from the brand's own page in `inbox/<product id>/found`. Move 4 to 6 that show the same color into `inbox/<product id>`. Finding a photo is not permission to use it, so check that with the brand.

## Approve a product

Each shortlisted product gets a folder, `inbox/<product id>`, with a `checklist.txt`. Do the checks in the TikTok app, then save the listing text as `listing.txt` and 4 to 6 real photos (JPG, PNG or WEBP) in that folder. Then run this with your own answers:

```bash
python -m pipeline approve PRODUCT_ID --badge yes --ai-allowed yes --photos-allowed yes
```

If the brand doesn't allow AI content, add `--real-footage` and film both clips yourself.

## Preview the editing style

```bash
python -m pipeline make --dry-run
```

This is free. It makes an 8-second sample from drawn placeholders, using the next layout each time. Look in the `output` folder. Add `--category handbags` or `--layout left_column` to choose.

## See where things stand

```bash
python -m pipeline status
```

## Settings

`config.yaml` holds the spending caps and scoring rules. `brands.yaml` holds your brands; your notes there are never changed.

Your keys, photos, product data and results stay on your computer. They are not uploaded to GitHub.

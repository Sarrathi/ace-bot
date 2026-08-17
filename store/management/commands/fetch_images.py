"""
Download every product's remote photo into the local media folder.

    python manage.py fetch_images

WHY THIS MATTERS:
seed_data points each product at an image hosted on a public CDN. That looks
great, but it needs internet. If the connection drops, every product image
goes blank.

This command downloads each one into media/products/ and attaches it to the
product's Image field, which takes priority over the URL. After running it once,
the storefront renders fully offline.

Run it once, then commit the media folder to GitHub.
"""

import os
import time
from urllib.parse import urlparse
from urllib.request import urlopen, Request

from django.core.files.base import ContentFile
from django.core.management.base import BaseCommand

from store.models import Product


class Command(BaseCommand):
    help = "Download remote product photos into media/ so the site works offline"

    def add_arguments(self, parser):
        parser.add_argument(
            "--force", action="store_true",
            help="Re-download even if the product already has a local image",
        )

    def handle(self, *args, **options):
        force = options["force"]
        products = Product.objects.exclude(image_url="")
        done = skipped = failed = 0

        self.stdout.write(f"Fetching photos for {products.count()} products...\n")

        for p in products:
            if p.image and not force:
                skipped += 1
                continue

            try:
                req = Request(p.image_url, headers={"User-Agent": "ACE-BOT-FYP/1.0"})
                with urlopen(req, timeout=20) as resp:
                    data = resp.read()

                ext = os.path.splitext(urlparse(p.image_url).path)[1] or ".webp"
                p.image.save(f"{p.slug}{ext}", ContentFile(data), save=True)
                done += 1
                self.stdout.write(f"  ok    {p.name}")
                time.sleep(0.12)  # be polite to the CDN

            except Exception as exc:  # noqa: BLE001
                failed += 1
                self.stdout.write(self.style.WARNING(
                    f"  fail  {p.name}: {type(exc).__name__}"
                ))

        self.stdout.write(self.style.SUCCESS(
            f"\nDownloaded {done}, skipped {skipped} already local, {failed} failed."
        ))
        if failed:
            self.stdout.write(
                "Failed ones still fall back to their URL while you have internet."
            )
        self.stdout.write(
            "\nYour storefront now works without internet. "
            "Commit the media/ folder to GitHub so it survives a laptop failure.\n"
        )

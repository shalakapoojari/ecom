from django.db import migrations


PAGES = [
    ("privacy-policy", "Privacy Policy", "<h2>Information we collect</h2><p>We use the information you provide to process orders, provide customer support, and meet legal obligations. Replace this draft with your reviewed privacy notice, including contact details and retention periods.</p>"),
    ("terms", "Terms and Conditions", "<h2>Orders and payment</h2><p>Orders are subject to availability and confirmation. Prices are displayed in INR. Replace this draft with reviewed terms covering cancellations, liability, and dispute resolution.</p>"),
    ("shipping-policy", "Shipping Policy", "<h2>Delivery</h2><p>We aim to dispatch orders promptly. Delivery estimates depend on destination and courier service. Add current dispatch timelines, service areas, and contact details.</p>"),
    ("returns-refunds", "Returns and Refund Policy", "<h2>Returns</h2><p>Contact customer support with your order number to request assistance. Add the approved return window, eligible conditions, and refund timelines before publishing this policy.</p>"),
    ("grievance-officer", "Contact and Grievance Officer", "<h2>Contact</h2><p>For order support, contact the store using the details on this website. Add the designated grievance officer’s name, postal address, and response hours before publishing.</p>"),
]


def seed_pages(apps, schema_editor):
    ContentPage = apps.get_model("storefront", "ContentPage")
    for slug, title, body in PAGES:
        ContentPage.objects.get_or_create(slug=slug, defaults={"title": title, "body": body, "is_published": True})


def unseed_pages(apps, schema_editor):
    # Keep editable policy content on reverse migration; removing it can discard edits.
    pass


class Migration(migrations.Migration):
    dependencies = [("storefront", "0003_mysql_product_fulltext")]
    operations = [migrations.RunPython(seed_pages, unseed_pages)]

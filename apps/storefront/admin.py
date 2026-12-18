from django.contrib import admin
from apps.storefront.models import ContactInquiry, ContentPage, HeroBanner, HomepageSection

admin.site.register(HeroBanner)
admin.site.register(HomepageSection)
admin.site.register(ContentPage)
admin.site.register(ContactInquiry)

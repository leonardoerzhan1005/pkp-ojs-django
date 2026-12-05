from django.contrib import admin

from core.models import Site

admin.site.site_header = "OJS administration"
admin.site.register(Site)

from django.contrib import admin
from .models import Plan, Customer, Subscription, Payment, Event, Audit

admin.site.register(Plan)

class ReadOnly(admin.ModelAdmin):
    def has_add_permission(self, request):
        return False
    def has_change_permission(self, request, obj=None):
        return False
    def has_delete_permission(self, request, obj=None):
        return False

for model in (Customer, Subscription, Payment, Event, Audit):
    admin.site.register(model, ReadOnly)

from django.contrib import admin

from .models import CollectionAccount, CollectionAccountItem


class CollectionAccountItemInline(admin.TabularInline):
    model = CollectionAccountItem
    extra = 0


@admin.register(CollectionAccount)
class CollectionAccountAdmin(admin.ModelAdmin):
    list_display = ('code', 'debtor_name', 'debtor_document', 'issue_date', 'total', 'status')
    list_filter = ('status', 'debtor_type')
    search_fields = ('debtor_name', 'debtor_document', 'number')
    inlines = [CollectionAccountItemInline]

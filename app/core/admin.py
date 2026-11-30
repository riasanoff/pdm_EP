from django.contrib import admin

from .models import AuditLog, BOMItem, File, MetadataField, Product, Profile


@admin.register(Profile)
class ProfileAdmin(admin.ModelAdmin):
    list_display = ('user', 'role')
    list_filter = ('role',)
    search_fields = ('user__username',)


@admin.register(Product)
class ProductAdmin(admin.ModelAdmin):
    list_display = ('designation', 'name', 'status', 'created_at')
    list_filter = ('status', 'created_at')
    search_fields = ('designation', 'name')
    readonly_fields = ('created_at', 'updated_at')
    fieldsets = (
        ('Основное', {
            'fields': ('designation', 'name', 'status', 'description')
        }),
        ('Служебное', {
            'fields': ('created_by', 'created_at', 'updated_at', 'is_deleted'),
            'classes': ('collapse',),
        }),
    )


@admin.register(File)
class FileAdmin(admin.ModelAdmin):
    list_display = ('original_name', 'product', 'file_type', 'size', 'revision',
                    'uploaded_by', 'uploaded_at')
    list_filter = ('file_type', 'is_checked_out')
    search_fields = ('original_name', 'file_hash', 'product__designation')
    readonly_fields = ('file_hash', 'size', 'uploaded_at',
                       'is_checked_out', 'checked_out_by', 'checked_out_at')


@admin.register(BOMItem)
class BOMItemAdmin(admin.ModelAdmin):
    list_display = ('parent', 'position', 'child', 'quantity')
    list_filter = ('parent',)
    search_fields = ('parent__designation', 'child__designation')


@admin.register(AuditLog)
class AuditLogAdmin(admin.ModelAdmin):
    list_display = ('timestamp', 'user', 'action', 'object_type', 'object_id', 'ip_address')
    list_filter = ('action', 'object_type')
    readonly_fields = ('user', 'action', 'object_type', 'object_id',
                       'details', 'timestamp', 'ip_address')
    date_hierarchy = 'timestamp'

    def has_add_permission(self, request):
        return False


@admin.register(MetadataField)
class MetadataFieldAdmin(admin.ModelAdmin):
    list_display = ('product', 'key', 'value')
    search_fields = ('product__designation', 'key', 'value')
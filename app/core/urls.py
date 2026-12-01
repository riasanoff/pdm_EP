from django.urls import path

from . import views

urlpatterns = [
    path('products/', views.product_list, name='product_list'),
    path('products/trash/', views.product_trash, name='product_trash'),
    path('products/create/', views.product_create, name='product_create'),
    path('products/<int:product_pk>/bom/', views.bom_edit, name='bom_edit'),
    path('products/<int:product_pk>/bom/save/', views.bom_save, name='bom_save'),
    path('products/<int:product_pk>/bom/cancel/', views.bom_cancel, name='bom_cancel'),
    
    # --- БЛОК РЕДАКТИРОВАНИЯ ЧЕРНОВИКА СОСТАВА ---
    path('bom/<int:product_pk>/change_child/<str:temp_id>/', views.bom_item_change_child, name='bom_item_change_child'),
    path('bom/<int:product_pk>/change_pos/<str:temp_id>/', views.bom_item_change_pos, name='bom_item_change_pos'),
    # ВОТ ЗДЕСЬ ИСПРАВЛЕНО: возвращаем views.bom_item_update_qty и имя bom_item_update_qty
    path('bom/<int:product_pk>/qty/<str:temp_id>/<str:action>/', views.bom_item_update_qty, name='bom_item_update_qty'),
    path('bom/<int:product_pk>/delete/<str:temp_id>/', views.bom_item_delete, name='bom_item_delete'),
    # ---------------------------------------------
    
    path('products/<int:product_pk>/bom/copy/', views.bom_copy, name='bom_copy'),
    path('products/export/', views.product_export, name='product_export'),
    path('products/<int:pk>/', views.product_detail, name='product_detail'),
    path('products/<int:pk>/edit/', views.product_edit, name='product_edit'),
    path('products/<int:pk>/approve/', views.product_approve, name='product_approve'),
    path('products/<int:pk>/reject/', views.product_reject, name='product_reject'),
    path('products/<int:pk>/archive/', views.product_archive, name='product_archive'),
    path('products/<int:pk>/delete/', views.product_delete, name='product_delete'),
    path('products/<int:pk>/restore/', views.product_restore, name='product_restore'),
    path('products/<int:pk>/hard_delete/', views.product_hard_delete, name='product_hard_delete'),
    path('products/<int:product_pk>/executions/bulk/', views.product_execution_bulk_create, name='product_execution_bulk_create'),
    path('products/<int:product_pk>/upload/', views.file_upload, name='file_upload'),
    path('products/<int:pk>/structure/', views.product_structure, name='product_structure'),
    path('products/<int:pk>/structure_up/', views.product_structure_up, name='product_structure_up'),
    path('files/<int:pk>/edit_type/', views.file_edit_type, name='file_edit_type'),
    path('files/<int:pk>/edit_name/', views.file_edit_name, name='file_edit_name'),
    path('files/checked_out/', views.file_checked_out_list, name='file_checked_out_list'),
    path('files/<int:pk>/view/', views.file_view, name='file_view'),
    path('files/<int:pk>/raw/', views.file_raw, name='file_raw'),
    path('files/<int:pk>/download/', views.file_download, name='file_download'),
    path('files/<int:pk>/checkout/', views.file_checkout, name='file_checkout'),
    path('files/<int:pk>/checkin/', views.file_checkin, name='file_checkin'),
    path('files/<int:pk>/new_version/', views.file_new_version, name='file_new_version'),
    path('files/<int:pk>/history/', views.file_history, name='file_history'),
    path('files/<int:pk>/delete/', views.file_delete, name='file_delete'),
    path('files/<int:pk>/restore/', views.file_restore, name='file_restore'),
    path('files/<int:pk>/hard_delete/', views.file_hard_delete, name='file_hard_delete'),
    path('products/import_standard/', views.product_import_standard, name='product_import_standard'),
    path('products/<int:pk>/submit_review/', views.product_submit_review, name='product_submit_review'),
    path('products/import_full/', views.product_import_full, name='product_import_full'),
    path('products/export_tree/', views.product_export_tree, name='product_export_tree'),
    path('files/reorder/', views.file_reorder, name='file_reorder'),
    path('files/<int:pk>/edit_comment/', views.file_edit_comment, name='file_edit_comment'),
]
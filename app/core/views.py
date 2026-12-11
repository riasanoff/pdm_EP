from .forms import ProductForm, BOMItemForm, ProductRejectForm, FileTypeForm, BOMCopyForm
from .forms import ProductForm, BOMItemForm, ProductRejectForm, FileTypeForm
from .forms import ProductForm, BOMItemForm, ProductRejectForm
from django.db.models import Exists, OuterRef
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db.models import Q
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.clickjacking import xframe_options_sameorigin
from django.urls import reverse
from .decorators import role_required
from .forms import ProductForm
from .models import AuditLog, BOMItem, File, Product
from .forms import ProductForm, BOMItemForm
import csv
import io
from django.http import HttpResponse
from django.core.files.storage import FileSystemStorage
import uuid
from decimal import Decimal
import json
from django.http import JsonResponse
from .forms import ProductForm, BOMItemForm, ProductRejectForm, FileTypeForm, FileRenameForm

def log_action(request, action, obj=None, details=''):
    """Пишем действие в журнал аудита."""
    AuditLog.objects.create(
        user=request.user if request.user.is_authenticated else None,
        action=action,
        object_type=obj.__class__.__name__ if obj else '',
        object_id=str(obj.pk) if obj else '',
        details=details,
        ip_address=request.META.get('REMOTE_ADDR'),
    )


# ============================================================
# Изделия
# ============================================================

@login_required
def product_list(request):
    query = request.GET.get('q', '').strip()
    show_archived = request.GET.get('show_archived') == '1'
    category = request.GET.get('category', 'all').strip()
    valid_categories = ('all', Product.CATEGORY_OWN, Product.CATEGORY_UKS, Product.CATEGORY_OTHER, Product.CATEGORY_STANDARD, Product.CATEGORY_PROJECT)
    if category not in valid_categories:
        category = 'all'

    sort = request.GET.get('sort', 'designation').strip()
    if sort not in ('designation', 'name'):
        sort = 'designation'
    sort_dir = request.GET.get('dir', 'asc').strip()
    if sort_dir not in ('asc', 'desc'):
        sort_dir = 'asc'

    # Добавляем аннотацию is_assembly: True, если есть хотя бы одна строка в BOM
    products = Product.objects.filter(is_deleted=False, base_product__isnull=True)\
        .select_related('created_by')\
        .prefetch_related('executions')\
        .annotate(
            is_assembly=Exists(BOMItem.objects.filter(parent=OuterRef('pk')))
        )

    if not show_archived:
        products = products.exclude(status=Product.STATUS_ARCHIVED)

    if category == 'all':
        # На вкладке "Все" скрываем стандартные изделия
        products = products.exclude(category=Product.CATEGORY_STANDARD)
    else:
        # На остальных вкладках показываем строго выбранный раздел
        products = products.filter(category=category)

    if query:
        products = products.filter(
            Q(designation__icontains=query) |
            Q(name__icontains=query) |
            Q(description__icontains=query)
        )

    order_field = sort if sort_dir == 'asc' else f'-{sort}'
    products = products.order_by(order_field)

    log_action(request, 'view_list', details=f'query={query}, category={category}')
    return render(request, 'core/product_list.html', {
        'products': products,
        'query': query,
        'show_archived': show_archived,
        'category': category,
        'sort': sort,
        'sort_dir': sort_dir,
    })


@login_required
def product_detail(request, pk):
    """Карточка изделия."""
    product = get_object_or_404(Product, pk=pk, is_deleted=False)

    bom_items = product.bom_items.select_related('child').all()
    where_used = product.where_used().select_related('parent', 'child')
    where_used_tree = product.where_used_tree(max_depth=10)
    
    files = product.files.filter(is_latest=True, is_deleted=False).select_related(
        'uploaded_by', 'checked_out_by'
    )
    
    # 1. Ищем первую картинку в файлах самого изделия
    image_preview = None
    for f in files:
        if f.file_type == 'image' or f.original_name.lower().endswith(('.jpg', '.jpeg', '.png', '.bmp')):
            image_preview = f
            break

    # 2. Если картинки нет и это исполнение — ищем у родителя
    if not image_preview and product.base_product:
        parent_files = product.base_product.files.filter(is_latest=True, is_deleted=False)
        for f in parent_files:
            if f.file_type == 'image' or f.original_name.lower().endswith(('.jpg', '.jpeg', '.png', '.bmp')):
                image_preview = f
                break

    metadata = product.metadata.all()

    log_action(request, 'view', product)
    return render(request, 'core/product_detail.html', {
        'product': product,
        'bom_items': bom_items,
        'where_used': where_used,
        'where_used_tree': where_used_tree,
        'files': files,
        'metadata': metadata,
        'image_preview': image_preview,
    })


@role_required('admin', 'engineer', 'approver')
def product_create(request):
    base_pk = request.GET.get('base_pk') or request.POST.get('base_product')
    base_product = None
    
    if base_pk:
        try:
            base_product = Product.objects.get(pk=base_pk)
            # --- НОВАЯ ПРОВЕРКА ---
            # Запрещаем создавать исполнение, если выбранное изделие уже является исполнением
            if base_product.base_product is not None:
                messages.error(request, 'Нельзя создать исполнение для изделия, которое само является исполнением.')
                return redirect('product_detail', pk=base_product.pk)
            # ----------------------
        except Product.DoesNotExist:
            pass

    is_execution = base_product is not None

    if request.method == 'POST':
        form = ProductForm(request.POST, is_execution=is_execution)
        if form.is_valid():
            product = form.save(commit=False)
            product.created_by = request.user
            
            # Жестко задаем статус
            product.status = Product.STATUS_DRAFT 
            
            if base_product:
                product.base_product = base_product
                product.name = base_product.name
                product.category = base_product.category
                
            product.save()
            log_action(request, 'create', product, details=f'designation={product.designation}')
            messages.success(request, f'Изделие «{product.designation}» создано')
            return redirect('product_detail', pk=product.pk)
    else:
        initial = {}
        if base_product:
            initial = {
                'base_product': base_product,
                'name': base_product.name,
                'category': base_product.category,
                'designation': f'{base_product.designation}-',
            }
        else:
            # Проверяем, не является ли это копированием
            copy_pk = request.GET.get('copy_pk')
            if copy_pk:
                try:
                    source = Product.objects.get(pk=copy_pk)
                    initial = {
                        'name': source.name,
                        'category': source.category,
                        'description': source.description,
                        'designation': f'{source.designation}-копия', # Подсказка для пользователя
                    }
                except Product.DoesNotExist:
                    pass

        form = ProductForm(initial=initial, is_execution=is_execution)

    return render(request, 'core/product_form.html', {
        'form': form,
        'title': 'Новое исполнение' if is_execution else 'Новое изделие',
        'submit_label': 'Создать',
        'is_execution': is_execution,
        'base_product': base_product,
    })


@role_required('admin', 'engineer', 'approver') # Добавили approver
def product_edit(request, pk):
    """Редактирование изделия."""
    product = get_object_or_404(Product, pk=pk, is_deleted=False)

    if product.status == Product.STATUS_ARCHIVED:
        messages.error(request, 'Изделие в архиве — редактирование заблокировано')
        return redirect('product_detail', pk=product.pk)

    if request.method == 'POST':
        form = ProductForm(request.POST, instance=product)
        if form.is_valid():
            product = form.save()
            log_action(request, 'edit', product,
                       details=f'designation={product.designation}')
            messages.success(request, f'Изделие «{product.designation}» обновлено')
            return redirect('product_detail', pk=product.pk)
    else:
        form = ProductForm(instance=product)

    return render(request, 'core/product_form.html', {
        'form': form,
        'title': f'Редактирование: {product.designation}',
        'submit_label': 'Сохранить',
        'product': product,
    })


@role_required('admin', 'engineer')
def product_archive(request, pk):
    """Перевод изделия в архив или возврат из архива."""
    product = get_object_or_404(Product, pk=pk, is_deleted=False)

    if request.method == 'POST':
        if product.status == Product.STATUS_ARCHIVED:
            product.status = Product.STATUS_DRAFT
            messages.success(request, f'Изделие «{product.designation}» возвращено из архива')
            log_action(request, 'unarchive', product,
                       details=f'designation={product.designation}')
        else:
            product.status = Product.STATUS_ARCHIVED
            messages.success(request, f'Изделие «{product.designation}» помещено в архив')
            log_action(request, 'archive', product,
                       details=f'designation={product.designation}')
        product.save(update_fields=['status'])
        return redirect('product_detail', pk=product.pk)

    return render(request, 'core/product_archive_confirm.html', {'product': product})


@role_required('admin')
def product_delete(request, pk):
    """Мягкое удаление изделия."""
    product = get_object_or_404(Product, pk=pk)

    if request.method == 'POST':
        product.is_deleted = True
        product.save(update_fields=['is_deleted'])
        log_action(request, 'delete', product,
                   details=f'designation={product.designation}')
        messages.success(request, f'Изделие «{product.designation}» удалено')
        return redirect('product_list')

    return render(request, 'core/product_delete_confirm.html', {'product': product})


# ============================================================
# Корзина изделий
# ============================================================

@role_required('admin')
def product_trash(request):
    """Корзина: удалённые изделия и файлы."""
    products = Product.objects.filter(is_deleted=True).select_related('created_by')
    files = File.objects.filter(is_deleted=True).select_related(
        'product', 'uploaded_by'
    )

    log_action(request, 'view_trash')
    return render(request, 'core/product_trash.html', {
        'products': products,
        'files': files,
    })


@role_required('admin')
def product_restore(request, pk):
    """Восстановление изделия из корзины."""
    product = get_object_or_404(Product, pk=pk, is_deleted=True)

    if request.method == 'POST':
        product.is_deleted = False
        product.save(update_fields=['is_deleted'])
        log_action(request, 'restore', product,
                   details=f'designation={product.designation}')
        messages.success(request, f'Изделие «{product.designation}» восстановлено')
        return redirect('product_trash')

    return render(request, 'core/product_restore_confirm.html', {'product': product})


@role_required('admin')
def product_hard_delete(request, pk):
    """Жёсткое удаление изделия из БД."""
    product = get_object_or_404(Product, pk=pk, is_deleted=True)

    used_in = BOMItem.objects.filter(child=product).count()
    has_children = BOMItem.objects.filter(parent=product).count()
    files_count = product.files.count()

    if request.method == 'POST':
        if used_in > 0:
            messages.error(
                request,
                f'Нельзя удалить: изделие входит в {used_in} сборок. '
                f'Сначала удалите его из состава.'
            )
            return redirect('product_trash')

        designation = product.designation
        log_action(request, 'hard_delete', product,
                   details=f'designation={designation}')
        product.delete()
        messages.success(request, f'Изделие «{designation}» удалено навсегда')
        return redirect('product_trash')

    return render(request, 'core/product_hard_delete_confirm.html', {
        'product': product,
        'used_in': used_in,
        'has_children': has_children,
        'files_count': files_count,
    })


# ============================================================
# Файлы — базовая работа
# ============================================================

@login_required
def file_download(request, pk):
    """Скачивание файла."""
    file_obj = get_object_or_404(File, pk=pk)
    if not file_obj.file or not file_obj.file.storage.exists(file_obj.file.name):
        raise Http404('Файл не найден на диске')

    log_action(request, 'download', file_obj,
               details=f'product={file_obj.product.designation}, name={file_obj.original_name}')

    return FileResponse(
        file_obj.file.open('rb'),
        as_attachment=True,
        filename=file_obj.original_name or file_obj.file.name,
    )


@role_required('admin', 'engineer')
def file_upload(request, product_pk):
    """Загрузка одного или нескольких файлов к изделию."""
    product = get_object_or_404(Product, pk=product_pk, is_deleted=False)

    if product.status == Product.STATUS_ARCHIVED:
        messages.error(request, 'Изделие в архиве — загрузка файлов заблокирована')
        return redirect('product_detail', pk=product.pk)

    if request.method == 'POST':
        file_type = request.POST.get('file_type', File.TYPE_OTHER)
        # Получаем список файлов (даже если он один)
        uploaded_files = request.FILES.getlist('file')

        if not uploaded_files or all(f.name == '' for f in uploaded_files):
            messages.error(request, 'Не выбраны файлы для загрузки')
            return redirect('product_detail', pk=product.pk)

        uploaded_count = 0
        
        # Проходимся циклом по каждому файлу
        for uploaded_file in uploaded_files:
            if not uploaded_file.name:
                continue
                
            file_obj = File.objects.create(
                product=product,
                file_type=file_type,
                file=uploaded_file,
                uploaded_by=request.user,
            )
            log_action(request, 'upload', file_obj,
                       details=f'product={product.designation}, name={file_obj.original_name}')
            uploaded_count += 1

        if uploaded_count > 0:
            messages.success(request, f'Успешно загружено файлов: {uploaded_count}')
        
        return redirect('product_detail', pk=product.pk)

    return render(request, 'core/file_upload.html', {
        'product': product,
        'file_types': File.TYPE_CHOICES,
    })


@role_required('admin', 'engineer')
def file_checkout(request, pk):
    """Взять файл на редактирование (check-out)."""
    file_obj = get_object_or_404(File, pk=pk)
    
    if file_obj.product.status == Product.STATUS_ARCHIVED:
        messages.error(request, 'Изделие в архиве — редактирование файлов заблокировано')
        return redirect('product_detail', pk=file_obj.product.pk)

    if file_obj.is_checked_out:
        messages.error(request, f'Файл уже взят пользователем {file_obj.checked_out_by}')
    else:
        # Берем файл
        file_obj.is_checked_out = True
        file_obj.checked_out_by = request.user
        file_obj.checked_out_at = timezone.now()
        file_obj.save()
        
        log_action(request, 'checkout', file_obj)
        
        # --- НОВАЯ ЛОГИКА: СБРОС СТАТУСА ИЗДЕЛИЯ ---
        product = file_obj.product
        if product.status in [Product.STATUS_APPROVED, Product.STATUS_PENDING]:
            product.status = Product.STATUS_DRAFT
            product.approved_by = None
            product.approved_at = None
            product.save(update_fields=['status', 'approved_by', 'approved_at'])
            log_action(request, 'status_reset', product, details='Изменение файла (check-out)')
            
            messages.warning(request, 'Файл взят на редактирование. Статус изделия сброшен на «В разработке». После внесения изменений не забудьте отправить изделие на проверку!')
        else:
            messages.success(request, 'Файл взят на редактирование')
        # ---------------------------------------------

    return redirect('product_detail', pk=file_obj.product.pk)


@role_required('admin', 'engineer')
def file_checkin(request, pk):
    """Вернуть файл из редактирования (с поддержкой принудительного возврата для админа)."""
    file_obj = get_object_or_404(File, pk=pk)
    
    if not file_obj.is_checked_out:
        messages.warning(request, 'Этот файл и так не находится на редактировании.')
        return redirect('file_checked_out_list')

    # Проверяем, является ли текущий пользователь владельцем файла или админом
    is_owner = file_obj.checked_out_by == request.user
    is_admin = request.user.profile.role == 'admin'
    
    if is_owner or is_admin:
        previous_user = file_obj.checked_out_by  # Запоминаем, кто держал файл
        
        file_obj.is_checked_out = False
        file_obj.checked_out_by = None
        file_obj.checked_out_at = None
        file_obj.save()
        
        if is_owner:
            log_action(request, 'checkin', file_obj)
            messages.success(request, 'Файл возвращён')
        else:
            # Если вернул админ, но не владелец
            log_action(request, 'force_checkin', file_obj, details=f'Принудительный возврат от {previous_user}')
            messages.warning(request, f'Вы принудительно вернули файл, который был взят пользователем {previous_user}.')
    else:
        messages.error(request, 'Вы не можете вернуть этот файл, так как он взят другим пользователем.')
        
    # Возвращаем туда, откуда пришли (обычно это страница списка)
    return redirect('file_checked_out_list')


@login_required
def file_view(request, pk):
    """Страница просмотра файла."""
    file_obj = get_object_or_404(File, pk=pk)
    if not file_obj.file or not file_obj.file.storage.exists(file_obj.file.name):
        raise Http404('Файл не найден на диске')

    log_action(request, 'view_file', file_obj,
               details=f'product={file_obj.product.designation}, name={file_obj.original_name}')

    return render(request, 'core/file_viewer.html', {
        'file': file_obj,
        'product': file_obj.product,
    })


@login_required
@xframe_options_sameorigin
def file_raw(request, pk):
    """Отдаём файл без Content-Disposition: attachment."""
    import mimetypes

    file_obj = get_object_or_404(File, pk=pk)
    if not file_obj.file or not file_obj.file.storage.exists(file_obj.file.name):
        raise Http404('Файл не найден на диске')

    response = FileResponse(file_obj.file.open('rb'))
    mime, _ = mimetypes.guess_type(file_obj.original_name or file_obj.file.name)
    if mime:
        response['Content-Type'] = mime
    return response


# ============================================================
# Файлы — версионность
# ============================================================

@role_required('admin', 'engineer')
def file_new_version(request, pk):
    """Загрузка новой Ревизия файла."""
    old_file = get_object_or_404(File, pk=pk)

    if old_file.product.status == Product.STATUS_ARCHIVED:
        messages.error(request, 'Изделие в архиве — создание новых версий заблокировано')
        return redirect('product_detail', pk=old_file.product.pk)

    if not old_file.is_latest:
        messages.error(request, 'Это не актуальная Ревизия файла')
        return redirect('product_detail', pk=old_file.product.pk)

    if old_file.is_checked_out and old_file.checked_out_by != request.user:
        messages.error(
            request,
            f'Файл взят на редактирование пользователем {old_file.checked_out_by}'
        )
        return redirect('product_detail', pk=old_file.product.pk)

    if request.method == 'POST':
        uploaded_file = request.FILES.get('file')
        comment = request.POST.get('comment', '').strip()

        if not uploaded_file:
            messages.error(request, 'Не выбран файл')
            return redirect('file_new_version', pk=pk)

        current_rev = old_file.revision or '01'
        try:
            n = int(current_rev)
            new_rev = f'{n + 1:02d}'
        except (ValueError, TypeError):
            new_rev = '02'

        new_file = File.objects.create(
            product=old_file.product,
            file_type=old_file.file_type,
            file=uploaded_file,
            original_name=uploaded_file.name,
            uploaded_by=request.user,
            revision=new_rev,
            previous_version=old_file,
            is_latest=True,
            comment=comment,
        )

        old_file.is_latest = False
        old_file.save(update_fields=['is_latest'])

        if old_file.is_checked_out:
            old_file.is_checked_out = False
            old_file.checked_out_by = None
            old_file.checked_out_at = None
            old_file.save(update_fields=[
                'is_checked_out', 'checked_out_by', 'checked_out_at',
            ])

        log_action(request, 'new_version', new_file,
                   details=f'product={old_file.product.designation}, '
                           f'name={new_file.original_name}, rev={new_rev}')
        messages.success(
            request,
            f'Загружена Ревизия {new_rev} для «{old_file.original_name}»'
        )
        return redirect('product_detail', pk=old_file.product.pk)

    return render(request, 'core/file_new_version.html', {
        'old_file': old_file,
        'product': old_file.product,
    })


@login_required
def file_history(request, pk):
    """История всех Версий файла."""
    file_obj = get_object_or_404(File, pk=pk)
    versions = file_obj.get_all_versions()

    log_action(request, 'view_history', file_obj,
               details=f'versions={len(versions)}')

    return render(request, 'core/file_history.html', {
        'file': file_obj,
        'product': file_obj.product,
        'versions': versions,
    })


# ============================================================
# Файлы — удаление и восстановление
# ============================================================

@role_required('admin')
def file_delete(request, pk):
    """Мягкое удаление файла."""
    file_obj = get_object_or_404(File, pk=pk)

    if file_obj.is_checked_out and file_obj.checked_out_by != request.user:
        messages.error(
            request,
            f'Файл взят на редактирование пользователем {file_obj.checked_out_by}'
        )
        return redirect('product_detail', pk=file_obj.product.pk)

    if request.method == 'POST':
        file_obj.is_deleted = True
        file_obj.save(update_fields=['is_deleted'])

        if file_obj.is_checked_out:
            file_obj.is_checked_out = False
            file_obj.checked_out_by = None
            file_obj.checked_out_at = None
            file_obj.save(update_fields=[
                'is_checked_out', 'checked_out_by', 'checked_out_at',
            ])

        log_action(request, 'file_delete', file_obj,
                   details=f'product={file_obj.product.designation}, '
                           f'name={file_obj.original_name}')
        messages.success(request, f'Файл «{file_obj.original_name}» удалён (в корзину)')
        return redirect('product_detail', pk=file_obj.product.pk)

    return render(request, 'core/file_delete_confirm.html', {'file': file_obj})


@role_required('admin')
def file_restore(request, pk):
    """Восстановление файла из корзины."""
    file_obj = get_object_or_404(File, pk=pk, is_deleted=True)

    if request.method == 'POST':
        file_obj.is_deleted = False
        file_obj.save(update_fields=['is_deleted'])
        log_action(request, 'file_restore', file_obj,
                   details=f'product={file_obj.product.designation}, '
                           f'name={file_obj.original_name}')
        messages.success(request, f'Файл «{file_obj.original_name}» восстановлен')
        return redirect('product_trash')

    return render(request, 'core/file_restore_confirm.html', {'file': file_obj})


@role_required('admin')
def file_hard_delete(request, pk):
    """Жёсткое удаление файла из БД и с диска."""
    file_obj = get_object_or_404(File, pk=pk, is_deleted=True)

    has_next = file_obj.next_versions.exists()

    if request.method == 'POST':
        if has_next:
            messages.error(
                request,
                'Нельзя удалить: от этой Ревизия зависят другие Ревизия файла. '
                'Сначала удалите их.'
            )
            return redirect('product_trash')

        original_name = file_obj.original_name

        try:
            file_obj.file.delete(save=False)
        except Exception:
            pass

        log_action(request, 'file_hard_delete', file_obj,
                   details=f'product={file_obj.product.designation}, name={original_name}')
        file_obj.delete()
        messages.success(request, f'Файл «{original_name}» удалён навсегда')
        return redirect('product_trash')

    return render(request, 'core/file_hard_delete_confirm.html', {
        'file': file_obj,
        'has_next': has_next,
    })

@login_required
def file_checked_out_list(request):
    """Список всех файлов, взятых на редактирование."""
    files = File.objects.filter(is_checked_out=True).select_related(
        'product', 'checked_out_by', 'uploaded_by'
    ).order_by('checked_out_by__username', 'product__designation')

    # Группируем по пользователям
    by_user = {}
    for f in files:
        user = f.checked_out_by
        if user not in by_user:
            by_user[user] = []
        by_user[user].append(f)

    log_action(request, 'view_checked_out', details=f'total={files.count()}')
    return render(request, 'core/file_checked_out.html', {
        'files': files,
        'by_user': by_user,
        'total': files.count(),
    })

@login_required
def product_export(request):
    """Выгрузка списка изделий в CSV с учётом текущих фильтров."""
    query = request.GET.get('q', '').strip()
    show_archived = request.GET.get('show_archived') == '1'
    category = request.GET.get('category', 'all').strip()

    # --- ВСТАВЛЯЕМ ПРОВЕРКУ СЮДА ---
    valid_categories = (
        'all', 
        Product.CATEGORY_OWN, 
        Product.CATEGORY_UKS, 
        Product.CATEGORY_OTHER, 
        Product.CATEGORY_STANDARD, 
        Product.CATEGORY_PROJECT  # Наша новая категория
    )
    if category not in valid_categories:
        category = 'all'
    # --------------------------------

    products = Product.objects.filter(is_deleted=False)

    if not show_archived:
        products = products.exclude(status=Product.STATUS_ARCHIVED)
        
    if category == 'all':
        # При выгрузке со вкладки "Все" также скрываем стандартные изделия
        products = products.exclude(category=Product.CATEGORY_STANDARD)
    elif category:
        products = products.filter(category=category)
        
    if query:
        products = products.filter(designation__icontains=query) | \
                   products.filter(name__icontains=query) | \
                   products.filter(description__icontains=query)

    products = products.order_by('designation')

    # Создаём ответ-файл с правильной кодировкой для Excel (BOM)
    response = HttpResponse(content_type='text/csv; charset=utf-8-sig')
    response['Content-Disposition'] = 'attachment; filename="pdm_products_export.csv"'

    writer = csv.writer(response, delimiter=';')
    
    # Заголовки таблицы
    writer.writerow([
        'Обозначение', 'Наименование', 'Раздел', 'Статус', 'Файлов', 'Использований'
    ])

    # Данные
    for p in products:
        writer.writerow([
            p.designation,
            p.name,
            p.get_category_display(),
            p.get_status_display(),
            p.files.count(),
            p.used_in.count(),
        ])

    log_action(request, 'export_products', details=f'count={products.count()}')
    return response 

# ============================================================
# Работа с составом (BOM) - Черновик (Draft)
# ============================================================

@role_required('admin', 'engineer')
def bom_edit(request, product_pk):
    """Редактирование состава изделия (в режиме черновика)."""
    product = get_object_or_404(Product, pk=product_pk, is_deleted=False)
    
    if product.status == Product.STATUS_ARCHIVED:
        messages.error(request, 'Изделие в архиве — редактирование состава заблокировано')
        return redirect('product_detail', pk=product.pk)

    draft_key = f'bom_draft_{product.pk}'
    draft = request.session.get(draft_key)

    if draft is None:
        draft = []
        for item in product.bom_items.all():
            draft.append({
                'child_pk': item.child.pk,
                'position': item.position,
                'quantity': str(item.quantity),
                'note': item.note,
                'temp_id': str(uuid.uuid4())
            })
    
    # --- ИСПРАВЛЕНИЕ: Чиним старые черновики, где temp_id = None или "" ---
    needs_update = False
    for item in draft:
        if not item.get('temp_id'):
            item['temp_id'] = str(uuid.uuid4())
            needs_update = True
            
    if needs_update or draft_key not in request.session:
        request.session[draft_key] = draft
    # ------------------------------------------------------------------------

    if request.method == 'POST':
        form = BOMItemForm(request.POST, parent_product=product)
        if form.is_valid():
            new_item = form.cleaned_data
            draft.append({
                'child_pk': new_item['child'].pk,
                'position': new_item['position'],
                'quantity': str(new_item['quantity']),
                'note': new_item['note'],
                'temp_id': str(uuid.uuid4())
            })
            request.session[draft_key] = draft
            messages.success(request, 'Позиция добавлена в черновик. Не забудьте сохранить!')
            return redirect('bom_edit', product_pk=product.pk)
    else:
        form = BOMItemForm(parent_product=product)

    display_items = []
    child_pks = [item['child_pk'] for item in draft]
    children = {c.pk: c for c in Product.objects.filter(pk__in=child_pks)}

    for item in draft:
        child = children.get(item['child_pk'])
        if child:
            display_items.append({
                'temp_id': item['temp_id'],
                'child': child,
                'position': item['position'],
                'quantity': Decimal(item['quantity']),
                'note': item['note']
            })

    try:
        display_items.sort(key=lambda x: int(x['position']) if x['position'] else 999999)
    except ValueError:
        pass

    return render(request, 'core/bom_edit.html', {
        'product': product,
        'bom_items': display_items,
        'form': form,
        'child_choices': form.fields['child'].choices,
    })


@role_required('admin', 'engineer')
def bom_item_change_child(request, product_pk, temp_id):
    """Замена компонента в черновике состава."""
    if request.method == 'POST':
        new_child_pk = request.POST.get('child_pk')
        if not new_child_pk:
            messages.error(request, 'Не выбрано новое изделие')
            return redirect('bom_edit', product_pk=product_pk)
            
        draft_key = f'bom_draft_{product_pk}'
        draft = request.session.get(draft_key, [])
        
        found = False
        for item in draft:
            # Сравниваем как строки
            if str(item.get('temp_id')) == str(temp_id):
                item['child_pk'] = int(new_child_pk)
                found = True
                break
                
        if not found:
            messages.error(request, 'Позиция не найдена в черновике. Возможно, сессия устарела. Обновите страницу.')
        else:
            request.session[draft_key] = draft
            messages.success(request, 'Компонент заменен в черновике. Не забудьте сохранить!')
            
    return redirect('bom_edit', product_pk=product_pk)


@role_required('admin', 'engineer')
def bom_item_change_pos(request, product_pk, temp_id):
    """Быстрое изменение номера позиции в черновике."""
    if request.method == 'POST':
        new_pos = request.POST.get('position', '').strip()
        
        draft_key = f'bom_draft_{product_pk}'
        draft = request.session.get(draft_key, [])
        
        found = False
        for item in draft:
            if str(item.get('temp_id')) == str(temp_id):
                item['position'] = new_pos
                found = True
                break
                
        if found:
            request.session[draft_key] = draft
            messages.success(request, f'Позиция изменена на «{new_pos}». Не забудьте сохранить!')
        else:
            messages.error(request, 'Строка не найдена в черновике.')
            
    return redirect('bom_edit', product_pk=product_pk)

@role_required('admin', 'engineer')
def bom_item_update_qty(request, product_pk, temp_id, action):
    """Изменение количества (+1/-1) в черновике."""
    draft_key = f'bom_draft_{product_pk}'
    draft = request.session.get(draft_key, [])
    
    found = False
    for item in draft:
        if str(item.get('temp_id')) == str(temp_id):
            try:
                # Безопасный парсинг: заменяем запятую на точку и преобразуем в Decimal
                qty_str = str(item.get('quantity', '1')).replace(',', '.')
                qty = Decimal(qty_str)
            except (ValueError, TypeError, Decimal.InvalidOperation):
                qty = Decimal('1.0')

            if action == 'inc':
                qty += 1
            elif action == 'dec' and qty > 1:
                qty -= 1
                
            # Сохраняем обратно в строковом виде (без лишних нулей: 1.000 -> 1)
            item['quantity'] = str(qty.normalize())
            found = True
            break
            
    if found:
        request.session[draft_key] = draft
        
    return redirect('bom_edit', product_pk=product_pk)

@role_required('admin', 'engineer')
def bom_item_delete(request, product_pk, temp_id):
    """Удаление позиции из черновика."""
    draft_key = f'bom_draft_{product_pk}'
    draft = request.session.get(draft_key, [])
    
    draft = [item for item in draft if item['temp_id'] != temp_id]
    request.session[draft_key] = draft
    
    messages.warning(request, 'Позиция удалена из черновика. Не забудьте сохранить!')
    return redirect('bom_edit', product_pk=product_pk)


@role_required('admin', 'engineer')
def bom_save(request, product_pk):
    """Сохранение черновика в базу данных."""
    product = get_object_or_404(Product, pk=product_pk)
    draft_key = f'bom_draft_{product.pk}'
    draft = request.session.get(draft_key)

    if draft is not None:
        # Удаляем старый состав
        product.bom_items.all().delete()
        # Создаем новый
        for item in draft:
            child = Product.objects.get(pk=item['child_pk'])
            BOMItem.objects.create(
                parent=product,
                child=child,
                position=item['position'],
                quantity=Decimal(item['quantity']),
                note=item['note']
            )
        del request.session[draft_key]
        log_action(request, 'save_bom', product, details=f'items={len(draft)}')
        messages.success(request, 'Состав успешно сохранен в базе данных!')
        
    return redirect('product_detail', pk=product.pk)


@role_required('admin', 'engineer')
def bom_cancel(request, product_pk):
    """Отмена редактирования (очистка черновика)."""
    draft_key = f'bom_draft_{product_pk}'
    if draft_key in request.session:
        del request.session[draft_key]
    messages.info(request, 'Изменения отменены.')
    return redirect('product_detail', pk=product_pk)


@role_required('admin', 'engineer')
def bom_copy(request, product_pk):
    """Копирование состава из другого изделия (в черновик)."""
    target_product = get_object_or_404(Product, pk=product_pk, is_deleted=False)

    if target_product.status == Product.STATUS_ARCHIVED:
        messages.error(request, 'Изделие в архиве — копирование заблокировано')
        return redirect('product_detail', pk=target_product.pk)

    if request.method == 'POST':
        form = BOMCopyForm(request.POST, target_product=target_product)
        if form.is_valid():
            source_product = form.cleaned_data['source_product']
            draft_key = f'bom_draft_{target_product.pk}'
            
            # Полностью очищаем текущий черновик перед копированием
            draft = []
            
            copied_count = 0
            for item in source_product.bom_items.all().order_by('position'):
                copied_count += 1
                
                # Защита от пустых позиций
                pos = item.position
                if not pos:
                    pos = str(copied_count)

                draft.append({
                    'child_pk': item.child.pk,
                    'position': pos,
                    'quantity': str(item.quantity),
                    'note': item.note,
                    'temp_id': str(uuid.uuid4())
                })

            request.session[draft_key] = draft
            messages.success(request, f'Скопировано {copied_count} позиций в черновик. Не забудьте нажать "Сохранить состав"!')
            return redirect('bom_edit', product_pk=target_product.pk)
    else:
        form = BOMCopyForm(target_product=target_product)

    return render(request, 'core/bom_copy.html', {
        'target_product': target_product,
        'form': form
    })

@role_required('admin', 'engineer')
def product_import_standard(request):
    """Массовый импорт стандартных изделий из CSV."""
    if request.method == 'POST':
        csv_file = request.FILES.get('csv_file')
        if not csv_file or not csv_file.name.endswith('.csv'):
            messages.error(request, 'Пожалуйста, загрузите файл в формате .CSV')
            return redirect('product_import_standard')

        # Читаем файл ОДИН раз
        raw_data = csv_file.read()
        
        # Пробуем разные кодировки
        data = None
        for encoding in ['utf-8-sig', 'cp1251', 'koi8-r', 'cp866']:
            try:
                data = raw_data.decode(encoding)
                break
            except UnicodeDecodeError:
                continue
                
        if not data:
            messages.error(request, 'Не удалось прочитать файл. Убедитесь, что он сохранен в UTF-8 или Windows-1251.')
            return redirect('product_import_standard')
            
        # Умное автоопределение разделителя (запятая, точка с запятой или табуляция)
        delimiter = ';' # по умолчанию
        try:
            dialect = csv.Sniffer().sniff(data[:1024])
            delimiter = dialect.delimiter
        except csv.Error:
            # Если Sniffer не справился, используем простой подсчет
            first_line = data.split('\n')[0]
            if first_line.count(',') > first_line.count(';'):
                delimiter = ','
            
        reader = csv.reader(io.StringIO(data), delimiter=delimiter)
        
        success_count = 0
        errors = []
        
        for row_num, row in enumerate(reader, 1):
            if not row or not row[0].strip():
                continue
                
            designation = row[0].strip()
            name = row[1].strip() if len(row) > 1 else 'Без названия'
            
            if Product.objects.filter(designation=designation).exists():
                errors.append(f'{designation} — уже есть в базе')
                continue
                
            Product.objects.create(
                designation=designation,
                name=name,
                category=Product.CATEGORY_STANDARD,
                status=Product.STATUS_APPROVED,
                created_by=request.user
            )
            success_count += 1
            
        log_action(request, 'import_standard', details=f'count={success_count}')
        
        if success_count > 0:
            messages.success(request, f'Успешно импортировано: {success_count} изделий.')
        if errors:
            for err in errors[:5]:
                messages.warning(request, f'Пропущено: {err}')
            if len(errors) > 5:
                messages.warning(request, f'... и ещё {len(errors) - 5} ошибок.')
                
        return redirect('/products/?category=standard')

    return render(request, 'core/product_import.html')

@role_required('admin', 'approver')
def product_approve(request, pk):
    """Утверждение изделия (перевод в статус 'Утверждён') и всех его исполнений."""
    product = get_object_or_404(Product, pk=pk, is_deleted=False)
    
    # Если текущий пользователь создатель, и он не админ — запрещаем
    if product.created_by == request.user and request.user.profile.role != 'admin':
        messages.error(request, 'Вы не можете утвердить изделие, которое создали сами. Это должен сделать другой проверяющий.')
        return redirect('product_detail', pk=product.pk)

    if product.status == Product.STATUS_APPROVED:
        messages.warning(request, 'Это изделие уже утверждено')
        return redirect('product_detail', pk=product.pk)
        
    if product.status == Product.STATUS_ARCHIVED:
        messages.error(request, 'Нельзя утвердить изделие, находящееся в архиве')
        return redirect('product_detail', pk=product.pk)

    if request.method == 'POST':
        # 1. Утверждаем само изделие
        product.status = Product.STATUS_APPROVED
        product.approved_by = request.user
        product.approved_at = timezone.now()
        product.save()
        
        log_action(request, 'approve', product, details=f'designation={product.designation}')
        
        # 2. Утверждаем все его исполнения
        executions = product.executions.filter(is_deleted=False)
        exec_count = 0
        
        for ex in executions:
            # Утверждаем только те, что еще не утверждены и не в архиве
            if ex.status != Product.STATUS_APPROVED and ex.status != Product.STATUS_ARCHIVED:
                ex.status = Product.STATUS_APPROVED
                ex.approved_by = request.user
                ex.approved_at = timezone.now()
                ex.save()
                log_action(request, 'approve', ex, details=f'designation={ex.designation} (авто вместе с родителем)')
                exec_count += 1

        if exec_count > 0:
            messages.success(request, f'Изделие «{product.designation}» и {exec_count} его исполнений успешно утверждены!')
        else:
            messages.success(request, f'Изделие «{product.designation}» успешно утверждено!')
            
        return redirect('product_detail', pk=product.pk)

    return render(request, 'core/product_approve_confirm.html', {'product': product})
    """Утверждение изделия (перевод в статус 'Утверждён')."""
    product = get_object_or_404(Product, pk=pk, is_deleted=False)
    
    # --- НОВАЯ ПРОВЕРКА ---
    # Если текущий пользователь создатель, и он не админ — запрещаем
    if product.created_by == request.user and request.user.profile.role != 'admin':
        messages.error(request, 'Вы не можете утвердить изделие, которое создали сами. Это должен сделать другой проверяющий.')
        return redirect('product_detail', pk=product.pk)
    # ----------------------

    if product.status == Product.STATUS_APPROVED:
        messages.warning(request, 'Это изделие уже утверждено')
        return redirect('product_detail', pk=product.pk)
        
    if product.status == Product.STATUS_ARCHIVED:
        messages.error(request, 'Нельзя утвердить изделие, находящееся в архиве')
        return redirect('product_detail', pk=product.pk)

    if request.method == 'POST':
        product.status = Product.STATUS_APPROVED
        product.approved_by = request.user
        product.approved_at = timezone.now()
        product.save()
        
        log_action(request, 'approve', product, 
                   details=f'designation={product.designation}')
        messages.success(request, f'Изделие «{product.designation}» успешно утверждено!')
        return redirect('product_detail', pk=product.pk)

    return render(request, 'core/product_approve_confirm.html', {'product': product})

@role_required('admin', 'approver')
def product_reject(request, pk):
    """Возврат изделия на доработку."""
    product = get_object_or_404(Product, pk=pk, is_deleted=False)
    
    if product.created_by == request.user and request.user.profile.role != 'admin':
        messages.error(request, 'Вы не можете вернуть на доработку изделие, которое создали сами.')
        return redirect('product_detail', pk=product.pk)

    if product.status == Product.STATUS_ARCHIVED:
        messages.error(request, 'Нельзя вернуть на доработку изделие из архива')
        return redirect('product_detail', pk=product.pk)

    if request.method == 'POST':
        form = ProductRejectForm(request.POST, instance=product)
        if form.is_valid():
            product = form.save(commit=False)
            product.status = Product.STATUS_REJECTED
            product.approved_by = None
            product.approved_at = None
            product.save()
            
            log_action(request, 'reject', product, 
                       details=f'designation={product.designation}')
            messages.warning(request, f'Изделие «{product.designation}» возвращено на доработку.')
            return redirect('product_detail', pk=product.pk)
    else:
        form = ProductRejectForm(instance=product)

    return render(request, 'core/product_reject_confirm.html', {
        'product': product,
        'form': form
    })

@role_required('admin', 'engineer', 'approver') # Добавили approver
def product_submit_review(request, pk):
    """Отправка изделия на проверку (с черновика или после доработки)."""
    product = get_object_or_404(Product, pk=pk, is_deleted=False)
    
    # Отправлять можно только из черновика или с доработки
    if product.status not in [Product.STATUS_DRAFT, Product.STATUS_REJECTED]:
        messages.warning(request, 'Это изделие нельзя отправить на проверку в текущем статусе.')
        return redirect('product_detail', pk=product.pk)

    if request.method == 'POST':
        product.status = Product.STATUS_PENDING
        # Очищаем старую причину возврата, если она была
        product.rejection_reason = None
        product.save()
        
        log_action(request, 'submit_review', product, details=f'designation={product.designation}')
        messages.success(request, f'Изделие «{product.designation}» отправлено на проверку.')
        return redirect('product_detail', pk=product.pk)

    return render(request, 'core/product_submit_review.html', {'product': product})

@role_required('admin', 'engineer')
def file_edit_type(request, pk):
    """Изменение типа существующего файла."""
    file_obj = get_object_or_404(File, pk=pk)
    
    if file_obj.product.status == Product.STATUS_ARCHIVED:
        messages.error(request, 'Изделие в архиве — редактирование запрещено')
        return redirect('product_detail', pk=file_obj.product.pk)

    if request.method == 'POST':
        form = FileTypeForm(request.POST, instance=file_obj)
        if form.is_valid():
            form.save()
            log_action(request, 'edit_file_type', file_obj, details=f'new_type={file_obj.file_type}')
            messages.success(request, f'Тип файла «{file_obj.original_name}» изменен')
            return redirect('product_detail', pk=file_obj.product.pk)
    else:
        form = FileTypeForm(instance=file_obj)

    return render(request, 'core/file_edit_type.html', {
        'file': file_obj,
        'form': form,
    })

@role_required('admin')
def product_import_full(request):
    """Импорт базовых изделий и исполнений из CSV (только админ)."""
    if request.method == 'POST':
        csv_file = request.FILES.get('csv_file')
        if not csv_file or not csv_file.name.endswith('.csv'):
            messages.error(request, 'Пожалуйста, загрузите файл в формате .CSV')
            return redirect('product_import_full')

        # Чтение с поддержкой UTF-8 и Windows-1251
        raw_data = csv_file.read()
        data = None
        for encoding in ['utf-8-sig', 'cp1251', 'koi8-r', 'cp866']:
            try:
                data = raw_data.decode(encoding)
                break
            except UnicodeDecodeError:
                continue
                
        if not data:
            messages.error(request, 'Ошибка кодировки файла.')
            return redirect('product_import_full')

        # Умное автоопределение разделителя
        delimiter = ';'
        try:
            dialect = csv.Sniffer().sniff(data[:1024])
            delimiter = dialect.delimiter
        except csv.Error:
            first_line = data.split('\n')[0]
            if first_line.count(',') > first_line.count(';'):
                delimiter = ','
            
        reader = csv.reader(io.StringIO(data), delimiter=delimiter)
        
        rows = []
        for row_num, row in enumerate(reader, 1):
            if not row or not row[0].strip():
                continue
            # Пропускаем строку заголовков
            if row_num == 1 and ('обозначение' in row[0].lower() or 'наименование' in row[0].lower()):
                continue
            rows.append(row)

        success_bases = 0
        success_execs = 0
        errors = []

        # --- ЭТАП 1: Создаем базовые изделия ---
        for row in rows:
            if len(row) < 3: continue
            designation = row[0].strip()
            name = row[1].strip() if len(row) > 1 else 'Без названия'
            category_raw = row[2].strip().lower() if len(row) > 2 else ''
            description = row[3].strip() if len(row) > 3 else ''
            base_desig = row[4].strip() if len(row) > 4 else ''

            # Если это базовое изделие (нет ссылки на родителя)
            if not base_desig:
                if Product.objects.filter(designation=designation).exists():
                    errors.append(f'{designation} — уже есть в базе')
                    continue
                
                # Определяем категорию
                category = Product.CATEGORY_OWN
                if 'укс' in category_raw: category = Product.CATEGORY_UKS
                elif 'проч' in category_raw: category = Product.CATEGORY_OTHER
                elif 'проект' in category_raw or 'альбом' in category_raw: 
                    category = Product.CATEGORY_PROJECT

                Product.objects.create(
                    designation=designation,
                    name=name,
                    category=category,
                    description=description,
                    status=Product.STATUS_DRAFT,
                    created_by=request.user
                )
                success_bases += 1

        # --- ЭТАП 2: Создаем исполнения ---
        for row in rows:
            if len(row) < 5: continue
            designation = row[0].strip()
            description = row[3].strip() if len(row) > 3 else ''
            base_desig = row[4].strip()

            if base_desig: # Если это исполнение
                if Product.objects.filter(designation=designation).exists():
                    errors.append(f'{designation} — уже есть в базе')
                    continue

                # Ищем родителя в базе (может быть только что создан или уже существовать)
                try:
                    base_product = Product.objects.get(designation=base_desig, base_product__isnull=True)
                except Product.DoesNotExist:
                    errors.append(f'Для {designation} не найдено базовое: {base_desig}')
                    continue

                Product.objects.create(
                    designation=designation,
                    name=base_product.name,          # Наследуем имя
                    category=base_product.category,  # Наследуем раздел
                    description=description,
                    status=base_product.status,      # Наследуем статус
                    base_product=base_product,
                    created_by=request.user
                )
                success_execs += 1

        log_action(request, 'import_full', details=f'bases={success_bases}, execs={success_execs}')
        
        if success_bases > 0 or success_execs > 0:
            messages.success(request, f'Импортировано базовых: {success_bases}, исполнений: {success_execs}.')
        if errors:
            for err in errors[:5]:
                messages.warning(request, err)
            if len(errors) > 5:
                messages.warning(request, f'... и ещё {len(errors) - 5} ошибок.')
                
        return redirect('product_list')

    return render(request, 'core/product_import_full.html')

@login_required
def product_structure(request, pk):
    """Визуализация структуры изделия (Дерево состава)."""
    product = get_object_or_404(Product, pk=pk, is_deleted=False)
    
    # --- ЭТАП 1: Считаем общее количество для 1 ед. головной сборки ---
    total_qty = {}
    
    def calc_total_qty(prod, multiplier, visited_path):
        # Пропускаем стандартные изделия при подсчете
        if prod.category == Product.CATEGORY_STANDARD and prod.pk != product.pk:
            return

        current_total = total_qty.get(prod.pk, Decimal('0.0'))
        total_qty[prod.pk] = current_total + multiplier
        
        if prod.pk in visited_path:
            return 
            
        for item in prod.bom_items.all():
            # Пропускаем стандартные изделия
            if item.child.category == Product.CATEGORY_STANDARD:
                continue
            calc_total_qty(item.child, multiplier * item.quantity, visited_path | {prod.pk})
            
    calc_total_qty(product, Decimal('1.0'), set())

    # --- ЭТАП 2: Рисуем график ---
    lines = ["graph TD"]
    visited = set()
    max_depth = 6  # Немного увеличим глубину, так как стандартные убрали

    def fmt_qty(q):
        if q == q.to_integral_value():
            return str(int(q))
        return str(q.normalize())

    def traverse(prod, depth, parent_id=None):
        if depth > max_depth:
            return
            
        # Если это стандартное изделие (и не корневое), не рисуем его
        if prod.category == Product.CATEGORY_STANDARD and depth > 0:
            return

        node_id = f"node_{prod.pk}" if parent_id is None else f"node_{prod.pk}_{depth}"
        
        is_repeat = prod.pk in visited and parent_id is not None
        
        # --- НОВАЯ ЛОГИКА ЦВЕТОВ ---
        if is_repeat:
            style_class = "repeat"
        elif depth == 0:
            style_class = "root_assembly" # Синий - головная
        elif prod.bom_items.exists():
            style_class = "assembly"      # Желтый - сборочная единица
        else:
            style_class = "part"          # Зеленый - деталь
        # ----------------------------

        qty_needed = total_qty.get(prod.pk, Decimal('0.0'))
        qty_str = fmt_qty(qty_needed)
        
        safe_name = prod.name.replace('"', '&quot;')
        label = f"<b>{prod.designation}</b><br/>{safe_name}<br/><b style='color:#dc2626; font-size:13px;'>Всего: {qty_str}</b>"
        
        lines.append(f'{node_id}["{label}"]:::{style_class}')
        
        if parent_id:
            lines.append(f'{parent_id} --> {node_id}')

        url = reverse('product_detail', kwargs={'pk': prod.pk})
        lines.append(f'click {node_id} href "{url}" "Перейти к {prod.designation}"')

        if is_repeat:
            return

        visited.add(prod.pk)
        for item in prod.bom_items.all():
            # Пропускаем стандартные изделия
            if item.child.category == Product.CATEGORY_STANDARD:
                continue
            traverse(item.child, depth + 1, node_id)

    traverse(product, 0)

    # --- НОВЫЕ СТИЛИ ---
    lines.append("classDef root_assembly fill:#dbeafe,stroke:#3b82f6,stroke-width:3px,color:#1e40af;")
    lines.append("classDef assembly fill:#fef3c7,stroke:#f59e0b,stroke-width:2px,color:#92400e;")
    lines.append("classDef part fill:#d1fae5,stroke:#10b981,stroke-width:2px,color:#065f46;")
    lines.append("classDef repeat fill:#fef2f2,stroke:#dc2626,stroke-width:2px,color:#991b1b,stroke-dasharray: 5 5;")

    mermaid_graph = "\n".join(lines)

    log_action(request, 'view_structure', product)
    return render(request, 'core/product_structure.html', {
        'product': product,
        'mermaid_graph': mermaid_graph,
    })


@login_required
def product_structure_up(request, pk):
    """Визуализация: в какие сборки входит изделие (дерево снизу вверх)."""
    product = get_object_or_404(Product, pk=pk, is_deleted=False)
    
    lines = ["graph BT"]
    max_depth = 6

    def traverse_up(prod, depth, child_id=None):
        if depth > max_depth:
            return

        # Пропускаем стандартные изделия (кроме самого корневого, если мы смотрим на стандартный болт)
        if prod.category == Product.CATEGORY_STANDARD and depth > 0:
            return

        node_id = f"node_{prod.pk}_{depth}"
        
        # --- НОВАЯ ЛОГИКА ЦВЕТОВ ---
        if depth == 0:
            style_class = "root_assembly" # Синий - текущее изделие
        elif prod.bom_items.exists():
            style_class = "assembly"      # Желтый - сборочная единица
        else:
            style_class = "part"          # Зеленый - деталь
        # ----------------------------
        
        safe_name = prod.name.replace('"', '&quot;')
        label = f"<b>{prod.designation}</b><br/>{safe_name}"
        
        lines.append(f'{node_id}["{label}"]:::{style_class}')
        
        if child_id:
            lines.append(f'{child_id} --> {node_id}')

        url = reverse('product_detail', kwargs={'pk': prod.pk})
        lines.append(f'click {node_id} href "{url}" "Перейти к {prod.designation}"')

        # Ищем всех родителей (сборки, куда входит эта деталь)
        for item in prod.used_in.all():
            # Если родитель - стандартное изделие (что маловероятно, но бывает), пропускаем
            if item.parent.category == Product.CATEGORY_STANDARD:
                continue
            traverse_up(item.parent, depth + 1, node_id)

    traverse_up(product, 0)

    # --- НОВЫЕ СТИЛИ ---
    lines.append("classDef root_assembly fill:#dbeafe,stroke:#3b82f6,stroke-width:3px,color:#1e40af;")
    lines.append("classDef assembly fill:#fef3c7,stroke:#f59e0b,stroke-width:2px,color:#92400e;")
    lines.append("classDef part fill:#d1fae5,stroke:#10b981,stroke-width:2px,color:#065f46;")
    lines.append("classDef repeat fill:#fef2f2,stroke:#dc2626,stroke-width:2px,color:#991b1b,stroke-dasharray: 5 5;")

    mermaid_graph = "\n".join(lines)

    log_action(request, 'view_structure_up', product)
    return render(request, 'core/product_structure.html', {
        'product': product,
        'mermaid_graph': mermaid_graph,
        'mode': 'up'
    })

@login_required
def product_export_tree(request):
    """Выгрузка всего дерева изделий в CSV (для Excel) с разбивкой по уровням."""
    response = HttpResponse(content_type='text/csv; charset=utf-8-sig')
    response['Content-Disposition'] = 'attachment; filename="pdm_structure_tree.csv"'

    writer = csv.writer(response, delimiter=';')
    
    # Заголовки колонок (до 6 уровней вложенности)
    writer.writerow([
        'Уровень 1 (Сборка)', 'Уровень 2', 'Уровень 3', 'Уровень 4', 'Уровень 5', 'Уровень 6'
    ])

    # Начинаем только с самых верхних сборок (которые никуда не входят)
    roots = Product.objects.filter(is_deleted=False, used_in__isnull=True).order_by('designation')

    def write_tree_node(prod, depth, visited):
        # Защита от циклов
        if prod.pk in visited:
            return

        # Создаем пустую строку из 6 колонок
        row = [''] * 6
        
        # Формируем текст (Обозначение — Наименование)
        label = f"{prod.designation} — {prod.name}"
        
        # Записываем текст на нужном уровне (0 = Уровень 1, 1 = Уровень 2 и т.д.)
        if depth < 6:
            row[depth] = label
        else:
            # Если вложенность глубже 6 уровней, пишем в последнюю колонку со стрелочкой
            row[5] += f" > {label}"
            
        writer.writerow(row)

        # Рекурсивно идем вглубь
        new_visited = visited | {prod.pk}
        for item in prod.bom_items.all():
            write_tree_node(item.child, depth + 1, new_visited)

    # Запускаем обход для каждой верхней сборки
    for root in roots:
        write_tree_node(root, 0, set())
        # Добавляем пустую строку между разными корневыми сборками для читаемости
        writer.writerow([])

    log_action(request, 'export_tree', details='Экспорт дерева состава')
    return response

@role_required('admin', 'engineer')
def bom_item_update_qty_db(request, pk, action):  # <-- ДОБАВЛЕН _db
    """Быстрое изменение количества (+1 или -1) прямо из таблицы (в БД)."""
    item = get_object_or_404(BOMItem, pk=pk)
    
    if item.parent.status == Product.STATUS_ARCHIVED:
        messages.error(request, 'Нельзя менять состав архивного изделия')
        return redirect('product_detail', pk=item.parent.pk)

    if action == 'inc':
        item.quantity += 1
    elif action == 'dec':
        if item.quantity > 1:
            item.quantity -= 1
        else:
            messages.warning(request, 'Количество не может быть меньше 1')
            return redirect('bom_edit', product_pk=item.parent.pk)

    item.save(update_fields=['quantity'])
    log_action(request, 'update_bom_qty', item.parent, details=f'{item.child.designation} -> {item.quantity}')
    
    return redirect('bom_edit', product_pk=item.parent.pk)

@role_required('admin', 'engineer')
def file_reorder(request):
    """Сохранение нового порядка файлов (AJAX)."""
    if request.method == 'POST':
        try:
            data = json.loads(request.body)
            file_ids = data.get('order', [])
            
            for index, file_id in enumerate(file_ids):
                # Обновляем порядок для каждого файла
                File.objects.filter(pk=file_id).update(sort_order=index)
                
            return JsonResponse({'status': 'ok'})
        except Exception as e:
            return JsonResponse({'status': 'error', 'message': str(e)}, status=400)
            
    return JsonResponse({'status': 'error', 'message': 'Invalid method'}, status=405)

@role_required('admin', 'engineer')
def product_execution_bulk_create(request, product_pk):
    """Массовое создание исполнений для базового изделия."""
    base_product = get_object_or_404(Product, pk=product_pk, is_deleted=False)

    # Защита от создания исполнений в исполнениях
    if base_product.base_product is not None:
        messages.error(request, 'Нельзя создать исполнение для изделия, которое само является исполнением.')
        return redirect('product_detail', pk=base_product.pk)

    if request.method == 'POST':
        bulk_data = request.POST.get('bulk_data', '')
        lines = bulk_data.strip().split('\n')
        
        success_count = 0
        errors = []

        for line_num, line in enumerate(lines, 1):
            line = line.strip()
            if not line:
                continue

            # Разделяем обозначение и описание (разделитель - точка с запятой)
            parts = line.split(';', 1)
            designation = parts[0].strip()
            description = parts[1].strip() if len(parts) > 1 else ''

            if not designation:
                continue

            # Проверка на дубликаты
            if Product.objects.filter(designation=designation).exists():
                errors.append(f'Строка {line_num}: {designation} — уже существует')
                continue

            # Создаем исполнение
            Product.objects.create(
                designation=designation,
                name=base_product.name,
                category=base_product.category,
                status=base_product.status,
                description=description,
                base_product=base_product,
                created_by=request.user
            )
            success_count += 1

        log_action(request, 'bulk_create_executions', base_product, details=f'count={success_count}')

        if success_count > 0:
            messages.success(request, f'Успешно создано исполнений: {success_count}.')
        if errors:
            for err in errors[:5]:
                messages.warning(request, err)
            if len(errors) > 5:
                messages.warning(request, f'... и ещё {len(errors) - 5} ошибок.')

        return redirect('product_detail', pk=base_product.pk)

    return render(request, 'core/product_execution_bulk_create.html', {
        'product': base_product
    })

@role_required('admin', 'engineer')
def file_edit_name(request, pk):
    """Изменение имени файла (без взятия на редактирование)."""
    file_obj = get_object_or_404(File, pk=pk)
    
    if file_obj.product.status == Product.STATUS_ARCHIVED:
        messages.error(request, 'Изделие в архиве — редактирование запрещено')
        return redirect('product_detail', pk=file_obj.product.pk)

    if request.method == 'POST':
        form = FileRenameForm(request.POST, instance=file_obj)
        if form.is_valid():
            form.save()
            log_action(request, 'rename_file', file_obj, details=f'new_name={file_obj.original_name}')
            messages.success(request, 'Имя файла успешно изменено')
            return redirect('product_detail', pk=file_obj.product.pk)
    else:
        form = FileRenameForm(instance=file_obj)

    return render(request, 'core/file_edit_name.html', {
        'file': file_obj,
        'form': form,
    })

@role_required('admin', 'engineer')
def file_edit_comment(request, pk):
    """Быстрое изменение комментария к версии файла."""
    file_obj = get_object_or_404(File, pk=pk)
    
    if request.method == 'POST':
        new_comment = request.POST.get('comment', '').strip()
        file_obj.comment = new_comment
        file_obj.save(update_fields=['comment'])
        
        log_action(request, 'edit_comment', file_obj, details=f'comment={new_comment[:50]}...')
        messages.success(request, 'Комментарий к версии обновлен.')
        
    return redirect('file_history', pk=file_obj.pk)
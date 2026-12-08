import hashlib
import os

from django.contrib.auth.models import User
from django.db import models


class Profile(models.Model):
    """Расширение стандартного пользователя — хранит роль."""

    ROLE_ADMIN = 'admin'
    ROLE_ENGINEER = 'engineer'
    ROLE_APPROVER = 'approver'  # <-- ВОТ ЭТА СТРОКА
    ROLE_VIEWER = 'viewer'
    ROLE_CHOICES = [
        (ROLE_ADMIN, 'Администратор'),
        (ROLE_ENGINEER, 'Инженер'),
        (ROLE_APPROVER, 'Проверяющий'), # <-- И ЭТА
        (ROLE_VIEWER, 'Просмотр'),
    ]

    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name='profile')
    role = models.CharField(
        max_length=20, choices=ROLE_CHOICES, default=ROLE_VIEWER,
        verbose_name='Роль',
    )

    class Meta:
        verbose_name = 'Профиль'
        verbose_name_plural = 'Профили'

    def __str__(self):
        return f'{self.user.username} ({self.get_role_display()})'


class Product(models.Model):
    """Изделие — центральная сущность PDM."""

    STATUS_DRAFT = 'draft'
    STATUS_PENDING = 'pending'
    STATUS_REJECTED = 'rejected'
    STATUS_APPROVED = 'approved'
    STATUS_ARCHIVED = 'archived'
    STATUS_CHOICES = [
        (STATUS_DRAFT, 'В разработке'),
        (STATUS_PENDING, 'На проверке'),
        (STATUS_REJECTED, 'На доработке'),
        (STATUS_APPROVED, 'Утверждён'),
        (STATUS_ARCHIVED, 'Архив'),
    ]
    CATEGORY_OWN = 'own'
    CATEGORY_UKS = 'uks'
    CATEGORY_OTHER = 'other'
    CATEGORY_STANDARD = 'standard'
    # --- НОВАЯ КАТЕГОРИЯ ---
    CATEGORY_PROJECT = 'project'  # <--- ДОБАВИТЬ ВОТ ЭТУ СТРОКУ

    CATEGORY_CHOICES = [
        (CATEGORY_OWN, 'ЭП'),
        (CATEGORY_UKS, 'УКС'),
        (CATEGORY_OTHER, 'Прочие'),
        (CATEGORY_STANDARD, 'Стандартные'),
        (CATEGORY_PROJECT, 'Проекты и альбомы'), # И заменить 'project' на переменную
    ]
    base_product = models.ForeignKey(
        'self',
        null=True,
        blank=True,
        on_delete=models.PROTECT,  # Запрещает удалять базовое, если есть исполнения
        related_name='executions',
        verbose_name='Базовое изделие',
        help_text='Заполняется только для исполнений. Оставьте пустым для базового изделия.'
    )
    designation = models.CharField(
        max_length=100, unique=True, verbose_name='Обозначение',
        help_text='Например: ЭП.00000.00.00',
    )
    name = models.CharField(max_length=255, verbose_name='Наименование')
    category = models.CharField(
        max_length=20, choices=CATEGORY_CHOICES, default=CATEGORY_OWN,
        db_index=True, verbose_name='Раздел',
    )
    
    status = models.CharField(
        max_length=20, choices=STATUS_CHOICES, default=STATUS_DRAFT,
        verbose_name='Статус',
    )
    approved_by = models.ForeignKey(
        User, null=True, blank=True, on_delete=models.SET_NULL,
        related_name='approved_products', verbose_name='Утвердил'
    )
    approved_at = models.DateTimeField(
        null=True, blank=True, verbose_name='Дата утверждения'
    )
    rejection_reason = models.TextField(
        blank=True, null=True, verbose_name='Причина возврата'
    )
    description = models.TextField(blank=True, verbose_name='Описание')
    created_by = models.ForeignKey(
        User, on_delete=models.PROTECT, related_name='created_products',
        verbose_name='Создал',
    )
    created_at = models.DateTimeField(auto_now_add=True, verbose_name='Создано')
    updated_at = models.DateTimeField(auto_now=True, verbose_name='Обновлено')
    is_deleted = models.BooleanField(default=False, verbose_name='Удалено')

    class Meta:
        ordering = ['designation']
        verbose_name = 'Изделие'
        verbose_name_plural = 'Изделия'

    def where_used(self):
        """Прямое вхождение: в каких сборках эта деталь используется как компонент."""
        return BOMItem.objects.filter(child=self).select_related('parent')

    def where_used_tree(self, max_depth=10):
        """Полное дерево вхождений — рекурсивно на все уровни вверх."""
        result = []
        visited = {self.pk}
        queue = [(self, 0, [self.designation])]

        while queue:
            current, depth, path = queue.pop(0)
            if depth >= max_depth:
                continue

            for item in BOMItem.objects.filter(child=current).select_related('parent'):
                parent = item.parent
                if parent.pk in visited:
                    result.append({
                        'product': parent,
                        'depth': depth + 1,
                        'via': item,
                        'path': path + [parent.designation],
                        'is_cycle': True,
                    })
                    continue
                visited.add(parent.pk)
                result.append({
                    'product': parent,
                    'depth': depth + 1,
                    'via': item,
                    'path': path + [parent.designation],
                    'is_cycle': False,
                })
                queue.append((parent, depth + 1, path + [parent.designation]))

        return result

    def __str__(self):
        return f'{self.designation} — {self.name}'


def file_upload_path(instance, filename):
    """Файлы складываем в подпапку по обозначению изделия."""
    designation = instance.product.designation.replace('/', '_').replace('\\', '_')
    return f'products/{designation}/{filename}'


class File(models.Model):
    """Файл, привязанный к изделию."""

    TYPE_MODEL = 'model'
    TYPE_DRAWING = 'drawing'
    TYPE_PDF = 'pdf'
    TYPE_DXF = 'dxf'
    TYPE_IGES = 'iges'
    TYPE_IMAGE = 'image'
    TYPE_OTHER = 'other'
    TYPE_CHOICES = [
        (TYPE_MODEL, '3D-модель'),
        (TYPE_DRAWING, 'Чертёж'),
        (TYPE_PDF, 'PDF'),
        (TYPE_DXF, 'DXF'),
        (TYPE_IGES, 'IGES'),
        (TYPE_IMAGE, 'Изображение'),
        (TYPE_OTHER, 'Другое'),
    ]

    product = models.ForeignKey(
        Product, on_delete=models.CASCADE, related_name='files',
        verbose_name='Изделие',
    )
    file_type = models.CharField(
        max_length=20, choices=TYPE_CHOICES, default=TYPE_OTHER,
        verbose_name='Тип файла',
    )
    file = models.FileField(upload_to=file_upload_path, verbose_name='Файл')
    original_name = models.CharField(max_length=255, blank=True, verbose_name='Имя файла')
    file_hash = models.CharField(max_length=64, blank=True, db_index=True, verbose_name='SHA-256')
    size = models.BigIntegerField(default=0, verbose_name='Размер, байт')
    revision = models.CharField(max_length=20, blank=True, default='01', verbose_name='Ревизия')
    uploaded_by = models.ForeignKey(
        User, on_delete=models.PROTECT, verbose_name='Загрузил',
    )
    uploaded_at = models.DateTimeField(auto_now_add=True, verbose_name='Загружено')
    sort_order = models.IntegerField(default=0, db_index=True, verbose_name='Порядок сортировки')
    is_checked_out = models.BooleanField(default=False, verbose_name='На редактировании')
    checked_out_by = models.ForeignKey(
        User, null=True, blank=True, on_delete=models.SET_NULL,
        related_name='checked_out_files', verbose_name='Взят',
    )
    checked_out_at = models.DateTimeField(null=True, blank=True, verbose_name='Взят в')

    is_deleted = models.BooleanField(
        default=False, db_index=True,
        verbose_name='Удалён',
    )
    
    # --- Версионность ---
    previous_version = models.ForeignKey(
        'self', null=True, blank=True,
        on_delete=models.SET_NULL,
        related_name='next_versions',
        verbose_name='Предыдущая Ревизия',
    )
    is_latest = models.BooleanField(
        default=True, db_index=True,
        verbose_name='Актуальная Ревизия',
    )
    comment = models.CharField(
        max_length=255, blank=True,
        verbose_name='Комментарий к Ревизия',
    )

    class Meta:
        ordering = ['sort_order', '-uploaded_at']  # Сначала по порядку, потом по дате
        verbose_name = 'Файл'
        verbose_name_plural = 'Файлы'

    def save(self, *args, **kwargs):
        if self.file and not self.original_name:
            self.original_name = os.path.basename(self.file.name)
        super().save(*args, **kwargs)
        if self.file and not self.file_hash:
            self.file_hash = self._calculate_hash()
            self.size = self.file.size
            super().save(update_fields=['file_hash', 'size'])

    def _calculate_hash(self):
        sha = hashlib.sha256()
        with self.file.open('rb') as f:
            for chunk in iter(lambda: f.read(8192), b''):
                sha.update(chunk)
        return sha.hexdigest()
    def get_root(self):
        """Возвращает самую первую (корневую) версию файла."""
        obj = self
        while obj.previous_version is not None:
            obj = obj.previous_version
        return obj

    def get_all_versions(self):
        """Возвращает все Ревизия файла (от корня ко всем потомкам), отсортированные по дате."""
        root = self.get_root()
        versions = [root]
        stack = list(root.next_versions.all())
        while stack:
            current = stack.pop()
            versions.append(current)
            stack.extend(current.next_versions.all())
        versions.sort(key=lambda v: v.uploaded_at)
        return versions
        
    def __str__(self):
        return self.original_name or self.file.name


class BOMItem(models.Model):
    """Строка состава изделия (Bill of Materials)."""

    parent = models.ForeignKey(
        Product, on_delete=models.CASCADE, related_name='bom_items',
        verbose_name='Родитель',
    )
    child = models.ForeignKey(
        Product, on_delete=models.PROTECT, related_name='used_in',
        verbose_name='Компонент',
    )
    position = models.CharField(max_length=20, blank=True, verbose_name='Позиция')
    quantity = models.DecimalField(
        max_digits=10, decimal_places=3, default=1, verbose_name='Количество',
    )
    note = models.CharField(max_length=255, blank=True, verbose_name='Примечание')

    class Meta:
        ordering = ['position']
        unique_together = [('parent', 'position')]
        verbose_name = 'Строка состава'
        verbose_name_plural = 'Состав изделия'

    def __str__(self):
        return f'{self.parent.designation} → {self.child.designation} × {self.quantity}'


class AuditLog(models.Model):
    """Журнал действий пользователей."""

    user = models.ForeignKey(
        User, null=True, on_delete=models.SET_NULL, verbose_name='Пользователь',
    )
    action = models.CharField(max_length=50, verbose_name='Действие')
    object_type = models.CharField(max_length=50, blank=True, verbose_name='Тип объекта')
    object_id = models.CharField(max_length=50, blank=True, verbose_name='ID объекта')
    details = models.TextField(blank=True, verbose_name='Детали')
    timestamp = models.DateTimeField(auto_now_add=True, verbose_name='Время')
    ip_address = models.GenericIPAddressField(null=True, blank=True, verbose_name='IP')

    class Meta:
        ordering = ['-timestamp']
        verbose_name = 'Запись аудита'
        verbose_name_plural = 'Журнал аудита'

    def __str__(self):
        return f'{self.timestamp:%Y-%m-%d %H:%M} {self.user} {self.action}'


class MetadataField(models.Model):
    """Гибкие пользовательские метаданные — задел на будущее."""

    product = models.ForeignKey(
        Product, on_delete=models.CASCADE, related_name='metadata',
        verbose_name='Изделие',
    )
    key = models.CharField(max_length=100, verbose_name='Ключ')
    value = models.TextField(blank=True, verbose_name='Значение')

    class Meta:
        unique_together = [('product', 'key')]
        verbose_name = 'Метаданное'
        verbose_name_plural = 'Метаданные'

    def __str__(self):
        return f'{self.product.designation}: {self.key}={self.value}'
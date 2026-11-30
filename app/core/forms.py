from django import forms
from django.forms.models import ModelChoiceIterator
from .models import Product, BOMItem, File


class ProductChoiceIterator(ModelChoiceIterator):
    """Группирует изделия на обычные и стандартные в выпадающем списке."""
    def __iter__(self):
        if self.field.empty_label is not None:
            yield ("", self.field.empty_label)
        
        # 1. Обычные изделия (ЭП, УКС, Прочие)
        normal_qs = self.queryset.exclude(category=Product.CATEGORY_STANDARD)
        if normal_qs.exists():
            yield ("Наши изделия", [
                (obj.pk, self.field.label_from_instance(obj))
                for obj in normal_qs
            ])
        
        # 2. Стандартные изделия (Болты, ГОСТы)
        std_qs = self.queryset.filter(category=Product.CATEGORY_STANDARD)
        if std_qs.exists():
            yield ("Стандартные изделия", [
                (obj.pk, self.field.label_from_instance(obj))
                for obj in std_qs
            ])


class ProductForm(forms.ModelForm):
    class Meta:
        model = Product
        fields = ['designation', 'name', 'category', 'description']
        widgets = {
            'designation': forms.TextInput(attrs={
                'placeholder': 'Например: ЭП.00000.00.00', 
                'style': 'width:100%; padding:8px; border:1px solid #ccc; border-radius:4px;',
                'autocomplete': 'off'  # <-- ОТКЛЮЧАЕМ ИСТОРИЮ
            }),
            'name': forms.TextInput(attrs={
                'placeholder': 'Наименование изделия', 
                'style': 'width:100%; padding:8px; border:1px solid #ccc; border-radius:4px;',
                'autocomplete': 'off'  # <-- ОТКЛЮЧАЕМ ИСТОРИЮ
            }),
            'category': forms.Select(attrs={'style': 'padding:8px; border:1px solid #ccc; border-radius:4px;'}),
            'description': forms.Textarea(attrs={
                'rows': 3, 
                'placeholder': 'Краткое описание', 
                'style': 'width:100%; padding:8px; border:1px solid #ccc; border-radius:4px; font-family:inherit;',
                'autocomplete': 'off'  # <-- ОТКЛЮЧАЕМ ИСТОРИЮ
            }),
        }
        labels = {
            'designation': 'Обозначение *',
            'name': 'Наименование *',
            'category': 'Раздел',
            'description': 'Описание',
        }

    def __init__(self, *args, **kwargs):
        is_execution = kwargs.pop('is_execution', False)
        super().__init__(*args, **kwargs)
        
        if is_execution:
            for field in ['name', 'category']:
                self.fields[field].widget = forms.HiddenInput()
                self.fields[field].required = False


class BOMItemForm(forms.ModelForm):
    class Meta:
        model = BOMItem
        fields = ['child', 'position', 'quantity', 'note']
        widgets = {
            'child': forms.Select(attrs={'style': 'width:100%; padding:8px; border:1px solid #ccc; border-radius:4px;'}),
            'position': forms.TextInput(attrs={'placeholder': 'Например: 1', 'style': 'width:100%; padding:8px; border:1px solid #ccc; border-radius:4px;'}),
            'quantity': forms.NumberInput(attrs={'placeholder': '1.000', 'style': 'width:100%; padding:8px; border:1px solid #ccc; border-radius:4px;'}),
            'note': forms.TextInput(attrs={'placeholder': 'Примечание (необязательно)', 'style': 'width:100%; padding:8px; border:1px solid #ccc; border-radius:4px;'}),
        }
        labels = {
            'child': 'Деталь/Сборка',
            'position': 'Позиция',
            'quantity': 'Количество',
            'note': 'Примечание',
        }

    def __init__(self, *args, **kwargs):
        parent_product = kwargs.pop('parent_product', None)
        super().__init__(*args, **kwargs)
        
        qs = Product.objects.filter(is_deleted=False).order_by('designation')
        if parent_product:
            qs = qs.exclude(pk=parent_product.pk)
            
        self.fields['child'].queryset = qs
        self.fields['child'].choices = ProductChoiceIterator(self.fields['child'])


class ProductRejectForm(forms.ModelForm):
    class Meta:
        model = Product
        fields = ['rejection_reason']
        widgets = {
            'rejection_reason': forms.Textarea(attrs={
                'rows': 4,
                'required': True,
                'placeholder': 'Опишите, что нужно исправить или доработать...',
                'style': 'width:100%; padding:8px; border:1px solid #ccc; border-radius:4px; font-family:inherit;'
            }),
        }
        labels = {
            'rejection_reason': 'Причина возврата *',
        }

class FileTypeForm(forms.ModelForm):
    class Meta:
        model = File
        fields = ['file_type']
        widgets = {
            'file_type': forms.Select(attrs={'style': 'padding:8px; border:1px solid #ccc; border-radius:4px; width:100%;'}),
        }
        labels = {
            'file_type': 'Тип файла',
        }

class BOMCopyForm(forms.Form):
    source_product = forms.ModelChoiceField(
        queryset=Product.objects.none(),
        label="Изделие-источник (откуда копируем)",
        widget=forms.Select(attrs={'style': 'width:100%; padding:8px; border:1px solid #ccc; border-radius:4px;'})
    )

    def __init__(self, *args, **kwargs):
        target_product = kwargs.pop('target_product', None)
        super().__init__(*args, **kwargs)
        
        # Исключаем текущее изделие и удаленные
        qs = Product.objects.filter(is_deleted=False)
        if target_product:
            qs = qs.exclude(pk=target_product.pk)
            
        # Показываем только те изделия, у которых есть состав (чтобы не копировать пустоту)
        qs = qs.filter(bom_items__isnull=False).distinct().order_by('designation')
        
        self.fields['source_product'].queryset = qs

class FileRenameForm(forms.ModelForm):
    class Meta:
        model = File
        fields = ['original_name']
        widgets = {
            'original_name': forms.TextInput(attrs={'style': 'width:100%; padding:8px; border:1px solid #ccc; border-radius:4px;'}),
        }
        labels = {
            'original_name': 'Имя файла',
        }
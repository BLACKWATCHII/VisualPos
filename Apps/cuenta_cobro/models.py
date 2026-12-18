from datetime import date
from decimal import Decimal

from django.contrib.auth.models import User
from django.db import models

from customer.models import Customer

from .letras import valor_en_letras


class CollectionAccount(models.Model):
    """Cuenta de cobro dirigida a una empresa o a una persona natural.

    Los datos del deudor y del emisor se guardan como copia en el documento:
    si después cambia el cliente o el NIT de la empresa, la cuenta ya emitida
    sigue mostrando lo que tenía cuando se hizo.
    """

    TYPE_COMPANY = 'empresa'
    TYPE_PERSON = 'persona'
    TYPE_CHOICES = [(TYPE_COMPANY, 'Empresa'), (TYPE_PERSON, 'Persona natural')]

    DOC_CHOICES = [
        ('NIT', 'NIT'),
        ('CC', 'Cédula de ciudadanía'),
        ('CE', 'Cédula de extranjería'),
        ('PAS', 'Pasaporte'),
    ]

    ACCOUNT_TYPE_CHOICES = [('ahorros', 'Ahorros'), ('corriente', 'Corriente')]

    STATUS_PENDING = 'pendiente'
    STATUS_PAID = 'pagada'
    STATUS_CANCELED = 'anulada'
    STATUS_CHOICES = [
        (STATUS_PENDING, 'Pendiente'),
        (STATUS_PAID, 'Pagada'),
        (STATUS_CANCELED, 'Anulada'),
    ]

    number = models.PositiveIntegerField('Consecutivo', unique=True)
    issue_date = models.DateField('Fecha', default=date.today)
    due_date = models.DateField('Fecha límite de pago', null=True, blank=True)
    city = models.CharField('Ciudad de expedición', max_length=100)

    # A quién se le cobra
    debtor_type = models.CharField('Tipo de deudor', max_length=10, choices=TYPE_CHOICES, default=TYPE_COMPANY)
    customer = models.ForeignKey(Customer, on_delete=models.SET_NULL, null=True, blank=True,
                                 related_name='collection_accounts', help_text='Cliente del que se tomaron los datos')
    debtor_name = models.CharField('Razón social o nombre', max_length=200)
    debtor_doc_type = models.CharField('Tipo de documento', max_length=5, choices=DOC_CHOICES, default='NIT')
    debtor_document = models.CharField('Número de documento', max_length=20)
    debtor_dv = models.CharField('DV', max_length=1, blank=True, default='')
    debtor_contact = models.CharField('Persona de contacto', max_length=150, blank=True, default='')
    debtor_address = models.CharField('Dirección', max_length=255, blank=True, default='')
    debtor_city = models.CharField('Ciudad', max_length=100, blank=True, default='')
    debtor_phone = models.CharField('Teléfono', max_length=20, blank=True, default='')
    debtor_email = models.EmailField('Correo electrónico', max_length=150, blank=True, default='')

    # Quién cobra (copia al momento de emitir)
    issuer_name = models.CharField('Nombre de quien cobra', max_length=200)
    issuer_document = models.CharField('Documento de quien cobra', max_length=30)

    concept = models.TextField('Por concepto de')
    total = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal('0'))

    # Datos para el pago
    bank = models.CharField('Banco', max_length=100, blank=True, default='')
    account_type = models.CharField('Tipo de cuenta', max_length=10, choices=ACCOUNT_TYPE_CHOICES, blank=True, default='')
    account_number = models.CharField('Número de cuenta', max_length=30, blank=True, default='')
    account_holder = models.CharField('Titular de la cuenta', max_length=200, blank=True, default='')

    not_vat_responsible = models.BooleanField('Incluir declaración de no responsable de IVA', default=True)
    notes = models.TextField('Observaciones', blank=True, default='')

    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default=STATUS_PENDING)
    paid_at = models.DateTimeField(null=True, blank=True)
    canceled_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    user = models.ForeignKey(User, on_delete=models.PROTECT, related_name='collection_accounts')

    class Meta:
        ordering = ['-number']
        verbose_name = 'Cuenta de cobro'
        verbose_name_plural = 'Cuentas de cobro'

    def __str__(self):
        return f'{self.code} - {self.debtor_name}'

    @property
    def code(self):
        return f'CC-{self.number:05d}'

    @property
    def is_editable(self):
        return self.status == self.STATUS_PENDING

    @property
    def is_overdue(self):
        return self.status == self.STATUS_PENDING and self.due_date is not None and self.due_date < date.today()

    @property
    def debtor_document_display(self):
        doc = self.debtor_document
        if self.debtor_doc_type == 'NIT' and self.debtor_dv:
            doc = f'{doc}-{self.debtor_dv}'
        return f'{self.debtor_doc_type} {doc}'

    @property
    def total_in_words(self):
        return valor_en_letras(self.total)

    def recalculate_total(self):
        self.total = sum((line.subtotal for line in self.items.all()), Decimal('0'))


class CollectionAccountItem(models.Model):
    account = models.ForeignKey(CollectionAccount, related_name='items', on_delete=models.CASCADE)
    position = models.PositiveSmallIntegerField(default=0)
    description = models.CharField('Descripción', max_length=255)
    quantity = models.DecimalField('Cantidad', max_digits=10, decimal_places=2, default=Decimal('1'))
    unit_value = models.DecimalField('Valor unitario', max_digits=14, decimal_places=2)

    class Meta:
        ordering = ['position', 'id']

    @property
    def subtotal(self):
        return (self.quantity * self.unit_value).quantize(Decimal('0.01'))

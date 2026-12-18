from datetime import date
from decimal import Decimal, InvalidOperation

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db import IntegrityError, transaction
from django.db.models import Q, Sum
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.utils.dateparse import parse_date
from django.views.decorators.http import require_POST

from customer.models import Customer

from .models import CollectionAccount, CollectionAccountItem
from .validacion import document_error, email_error, nit_dv, phone_error

TEMPLATE_PDF = 'cuenta_cobro/cc_pdf.html'
MESES_ES = ['enero', 'febrero', 'marzo', 'abril', 'mayo', 'junio', 'julio', 'agosto',
            'septiembre', 'octubre', 'noviembre', 'diciembre']
MAX_LINES = 50


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _to_decimal(value):
    """'1.250.000' / '1250000' / '1250000.50' -> Decimal; None si no es número."""
    text = str(value or '').strip().replace('$', '').replace(' ', '')
    if not text:
        return None
    # En pantalla se usa punto de miles y coma decimal (formato colombiano)
    if ',' in text:
        text = text.replace('.', '').replace(',', '.')
    elif text.count('.') > 1 or (text.count('.') == 1 and len(text.split('.')[1]) == 3):
        text = text.replace('.', '')
    try:
        return Decimal(text)
    except InvalidOperation:
        return None


def _next_number():
    last = (
        CollectionAccount.objects.select_for_update()
        .order_by('-number')
        .values_list('number', flat=True)
        .first()
    )
    return (last or 0) + 1


def _fecha_larga(d):
    return f'{d.day} de {MESES_ES[d.month - 1]} de {d.year}' if d else ''


def _clean(post, key, max_len=None):
    value = ' '.join((post.get(key) or '').split())
    return value[:max_len] if max_len else value


def _read_lines(post):
    """Devuelve (lineas, errores). Cada línea: (descripcion, cantidad, valor_unitario)."""
    descriptions = post.getlist('line_description')
    quantities = post.getlist('line_quantity')
    values = post.getlist('line_value')
    lines, errors = [], []
    for n, (desc, raw_qty, raw_val) in enumerate(zip(descriptions, quantities, values), start=1):
        desc = ' '.join((desc or '').split())
        if not desc and not (raw_val or '').strip():
            continue  # fila vacía
        qty = _to_decimal(raw_qty) if (raw_qty or '').strip() else Decimal('1')
        val = _to_decimal(raw_val)
        if not desc:
            errors.append(f'Línea {n}: escribe la descripción.')
            continue
        if len(desc) > 255:
            errors.append(f'Línea {n}: la descripción no puede pasar de 255 caracteres.')
            continue
        if qty is None or qty <= 0 or qty > Decimal('99999999'):
            errors.append(f'Línea {n} ("{desc[:40]}"): la cantidad debe ser mayor a 0.')
            continue
        if val is None or val <= 0 or val > Decimal('999999999999'):
            errors.append(f'Línea {n} ("{desc[:40]}"): el valor debe ser mayor a 0.')
            continue
        lines.append((desc, qty.quantize(Decimal('0.01')), val.quantize(Decimal('0.01'))))
    if not lines and not errors:
        errors.append('Agrega al menos un ítem con descripción y valor.')
    if len(lines) > MAX_LINES:
        errors.append(f'Máximo {MAX_LINES} ítems por cuenta de cobro.')
    return lines, errors


def _validate(post):
    """Lee y valida el formulario. Devuelve (datos, lineas, errores)."""
    errors = []
    d = {
        'debtor_type': post.get('debtor_type') or '',
        'customer_id': post.get('customer') or '',
        'debtor_name': _clean(post, 'debtor_name', 200),
        'debtor_doc_type': post.get('debtor_doc_type') or '',
        'debtor_document': _clean(post, 'debtor_document').replace(' ', ''),
        'debtor_dv': _clean(post, 'debtor_dv'),
        'debtor_contact': _clean(post, 'debtor_contact', 150),
        'debtor_address': _clean(post, 'debtor_address', 255),
        'debtor_city': _clean(post, 'debtor_city', 100),
        'debtor_phone': _clean(post, 'debtor_phone', 20),
        'debtor_email': _clean(post, 'debtor_email').lower(),
        'issuer_name': _clean(post, 'issuer_name', 200),
        'issuer_document': _clean(post, 'issuer_document', 30),
        'city': _clean(post, 'city', 100),
        'concept': (post.get('concept') or '').strip(),
        'bank': _clean(post, 'bank', 100),
        'account_type': post.get('account_type') or '',
        'account_number': _clean(post, 'account_number').replace(' ', '').replace('-', ''),
        'account_holder': _clean(post, 'account_holder', 200),
        'not_vat_responsible': bool(post.get('not_vat_responsible')),
        'notes': (post.get('notes') or '').strip(),
    }
    is_company = d['debtor_type'] == CollectionAccount.TYPE_COMPANY
    if d['debtor_type'] not in dict(CollectionAccount.TYPE_CHOICES):
        errors.append('Indica si la cuenta va para una empresa o una persona.')

    if len(d['debtor_name']) < 3:
        errors.append('Escribe la razón social de la empresa.' if is_company else 'Escribe el nombre completo de la persona.')

    if d['debtor_doc_type'] not in dict(CollectionAccount.DOC_CHOICES):
        errors.append('Selecciona el tipo de documento.')
    else:
        err = document_error(d['debtor_doc_type'], d['debtor_document'])
        if err:
            errors.append(err)
        elif d['debtor_doc_type'] == 'NIT':
            expected = str(nit_dv(d['debtor_document']))
            if d['debtor_dv'] and d['debtor_dv'] != expected:
                errors.append(f'El dígito de verificación no corresponde al NIT {d["debtor_document"]} (debe ser {expected}).')
            d['debtor_dv'] = expected
    if d['debtor_doc_type'] != 'NIT':
        d['debtor_dv'] = ''

    for err in (email_error(d['debtor_email']), phone_error(d['debtor_phone'])):
        if err:
            errors.append(err)

    if len(d['issuer_name']) < 3:
        errors.append('Escribe el nombre de quien cobra.')
    if not d['issuer_document']:
        errors.append('Escribe el documento (NIT o cédula) de quien cobra.')
    if not d['city']:
        errors.append('Escribe la ciudad donde se expide la cuenta de cobro.')
    if len(d['concept']) < 5:
        errors.append('Escribe por qué concepto se cobra.')

    d['issue_date'] = parse_date((post.get('issue_date') or '').strip())
    d['due_date'] = parse_date((post.get('due_date') or '').strip()) if (post.get('due_date') or '').strip() else None
    if d['issue_date'] is None:
        errors.append('La fecha no es válida.')
    elif d['due_date'] and d['due_date'] < d['issue_date']:
        errors.append('La fecha límite de pago no puede ser anterior a la fecha de la cuenta.')
    if (post.get('due_date') or '').strip() and d['due_date'] is None:
        errors.append('La fecha límite de pago no es válida.')

    has_bank_data = any([d['bank'], d['account_type'], d['account_number'], d['account_holder']])
    if has_bank_data:
        if not d['bank']:
            errors.append('Datos de pago: falta el banco.')
        if d['account_type'] not in dict(CollectionAccount.ACCOUNT_TYPE_CHOICES):
            errors.append('Datos de pago: selecciona si la cuenta es de ahorros o corriente.')
        if not d['account_number'].isdigit() or not 6 <= len(d['account_number']) <= 20:
            errors.append('Datos de pago: el número de cuenta solo lleva números (entre 6 y 20).')

    lines, line_errors = _read_lines(post)
    errors.extend(line_errors)
    return d, lines, errors


def _defaults_from_last():
    """La empresa casi siempre cobra con los mismos datos: se toman de la última cuenta."""
    last = CollectionAccount.objects.order_by('-number').first()
    base = {
        'issuer_name': getattr(settings, 'COMPANY_NAME', ''),
        'issuer_document': f"NIT {getattr(settings, 'COMPANY_NIT', '')}".strip(),
        'city': '', 'bank': '', 'account_type': '', 'account_number': '', 'account_holder': '',
    }
    if last:
        for key in base:
            base[key] = getattr(last, key) or base[key]
    return base


def _initial(account=None, posted=None):
    today = date.today().isoformat()
    if posted is not None:
        data = {k: posted.get(k, '') for k in (
            'debtor_type', 'customer', 'debtor_name', 'debtor_doc_type', 'debtor_document', 'debtor_dv',
            'debtor_contact', 'debtor_address', 'debtor_city', 'debtor_phone', 'debtor_email', 'issuer_name',
            'issuer_document', 'city', 'concept', 'bank', 'account_type', 'account_number', 'account_holder',
            'notes', 'issue_date', 'due_date')}
        data['not_vat_responsible'] = bool(posted.get('not_vat_responsible'))
        data['lines'] = [
            {'description': a, 'quantity': b, 'value': c}
            for a, b, c in zip(posted.getlist('line_description'), posted.getlist('line_quantity'), posted.getlist('line_value'))
            if (a or '').strip() or (c or '').strip()
        ]
        return data
    if account is not None:
        data = {f: getattr(account, f) for f in (
            'debtor_type', 'debtor_name', 'debtor_doc_type', 'debtor_document', 'debtor_dv', 'debtor_contact',
            'debtor_address', 'debtor_city', 'debtor_phone', 'debtor_email', 'issuer_name', 'issuer_document',
            'city', 'concept', 'bank', 'account_type', 'account_number', 'account_holder', 'notes',
            'not_vat_responsible')}
        data['customer'] = str(account.customer_id or '')
        data['issue_date'] = account.issue_date.isoformat()
        data['due_date'] = account.due_date.isoformat() if account.due_date else ''
        data['lines'] = [
            {'description': l.description, 'quantity': f'{l.quantity.normalize():f}', 'value': f'{l.unit_value:.0f}' if l.unit_value == l.unit_value.to_integral() else str(l.unit_value)}
            for l in account.items.all()
        ]
        return data
    data = {
        'debtor_type': CollectionAccount.TYPE_COMPANY, 'customer': '', 'debtor_name': '', 'debtor_doc_type': 'NIT',
        'debtor_document': '', 'debtor_dv': '', 'debtor_contact': '', 'debtor_address': '', 'debtor_city': '',
        'debtor_phone': '', 'debtor_email': '', 'concept': '', 'notes': '', 'not_vat_responsible': True,
        'issue_date': today, 'due_date': '', 'lines': [],
    }
    data.update(_defaults_from_last())
    return data


def _form_context(account=None, posted=None):
    customers = [
        {
            'id': c.id, 'name': f'{c.name} {c.lastname}'.strip(), 'document': c.cedula or '',
            'address': c.address or '', 'city': c.city or '', 'phone': c.phone or '', 'email': c.email or '',
        }
        for c in Customer.objects.order_by('name', 'lastname').only('id', 'name', 'lastname', 'cedula', 'address', 'city', 'phone', 'email')
    ]
    return {
        'account': account,
        'initial': _initial(account=account, posted=posted),
        'customers': customers,
        'doc_choices': CollectionAccount.DOC_CHOICES,
        'account_type_choices': CollectionAccount.ACCOUNT_TYPE_CHOICES,
    }


def _save(request, account=None):
    d, lines, errors = _validate(request.POST)
    if errors:
        return None, errors
    raw_customer = str(d.pop('customer_id') or '')
    customer = Customer.objects.filter(pk=int(raw_customer)).first() if raw_customer.isdigit() else None

    is_new = account is None
    for attempt in range(3):
        try:
            with transaction.atomic():
                if is_new:
                    account = CollectionAccount(number=_next_number(), user=request.user)
                for key, value in d.items():
                    setattr(account, key, value)
                account.customer = customer
                account.save()
                account.items.all().delete()
                CollectionAccountItem.objects.bulk_create([
                    CollectionAccountItem(account=account, position=i, description=desc, quantity=qty, unit_value=val)
                    for i, (desc, qty, val) in enumerate(lines)
                ])
                account.recalculate_total()
                account.save(update_fields=['total', 'updated_at'])
            return account, []
        except IntegrityError:
            if not is_new or attempt == 2:
                raise
    return account, []


# ---------------------------------------------------------------------------
# Pantallas
# ---------------------------------------------------------------------------

@login_required
def cc_list(request):
    qs = CollectionAccount.objects.select_related('user')
    search = (request.GET.get('q') or '').strip()
    if search:
        filters = Q(debtor_name__icontains=search) | Q(debtor_document__icontains=search) | Q(concept__icontains=search)
        digits = ''.join(ch for ch in search if ch.isdigit())
        if digits and len(digits) <= 9:
            filters |= Q(number=int(digits))
        qs = qs.filter(filters)
    status = request.GET.get('status') or ''
    if status in dict(CollectionAccount.STATUS_CHOICES):
        qs = qs.filter(status=status)

    pending = CollectionAccount.objects.filter(status=CollectionAccount.STATUS_PENDING)
    summary = {
        'pending_count': pending.count(),
        'pending_total': pending.aggregate(t=Sum('total'))['t'] or 0,
        'overdue_count': pending.filter(due_date__lt=date.today()).count(),
    }
    page = Paginator(qs, 25).get_page(request.GET.get('page'))
    return render(request, 'cuenta_cobro/cc_list.html', {
        'page': page, 'search': search, 'status': status,
        'status_choices': CollectionAccount.STATUS_CHOICES, 'summary': summary,
    })


@login_required
def cc_create(request):
    if request.method == 'POST':
        account, errors = _save(request)
        if not errors:
            messages.success(request, f'Cuenta de cobro {account.code} creada por ${account.total:,.0f}.'.replace(',', '.'))
            return redirect('cc_list')
        for err in errors:
            messages.error(request, err)
        return render(request, 'cuenta_cobro/cc_form.html', _form_context(posted=request.POST))
    return render(request, 'cuenta_cobro/cc_form.html', _form_context())


@login_required
def cc_edit(request, cc_id):
    account = get_object_or_404(CollectionAccount.objects.prefetch_related('items'), pk=cc_id)
    if not account.is_editable:
        messages.error(request, f'La cuenta {account.code} está {account.get_status_display().lower()} y no se puede editar.')
        return redirect('cc_list')
    if request.method == 'POST':
        saved, errors = _save(request, account=account)
        if not errors:
            messages.success(request, f'Cuenta de cobro {saved.code} actualizada.')
            return redirect('cc_list')
        for err in errors:
            messages.error(request, err)
        return render(request, 'cuenta_cobro/cc_form.html', _form_context(account=account, posted=request.POST))
    return render(request, 'cuenta_cobro/cc_form.html', _form_context(account=account))


def _pdf_context(account):
    return {
        'cc': account,
        'items': list(account.items.all()),
        'fecha_larga': _fecha_larga(account.issue_date),
        'vence_larga': _fecha_larga(account.due_date),
    }


@login_required
def cc_preview(request, cc_id):
    account = get_object_or_404(CollectionAccount, pk=cc_id)
    return render(request, TEMPLATE_PDF, _pdf_context(account))


@login_required
def cc_pdf(request, cc_id):
    from Invoice.views import render_pdf_with_puppeteer  # import local: es pesado

    account = get_object_or_404(CollectionAccount, pk=cc_id)
    return render_pdf_with_puppeteer(TEMPLATE_PDF, _pdf_context(account), filename=f'Cuenta_de_cobro_{account.code}.pdf')


def _change_status(request, cc_id, new_status, verb):
    with transaction.atomic():
        account = get_object_or_404(CollectionAccount.objects.select_for_update(), pk=cc_id)
        if account.status != CollectionAccount.STATUS_PENDING:
            messages.error(request, f'La cuenta {account.code} ya está {account.get_status_display().lower()}.')
            return redirect('cc_list')
        account.status = new_status
        stamp_field = 'paid_at' if new_status == CollectionAccount.STATUS_PAID else 'canceled_at'
        setattr(account, stamp_field, timezone.now())
        account.save(update_fields=['status', stamp_field, 'updated_at'])
        messages.success(request, f'Cuenta de cobro {account.code} {verb}.')
    return redirect('cc_list')


@login_required
@require_POST
def cc_mark_paid(request, cc_id):
    return _change_status(request, cc_id, CollectionAccount.STATUS_PAID, 'marcada como pagada')


@login_required
@require_POST
def cc_cancel(request, cc_id):
    return _change_status(request, cc_id, CollectionAccount.STATUS_CANCELED, 'anulada')

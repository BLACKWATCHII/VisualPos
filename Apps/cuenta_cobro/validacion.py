"""Reglas de validación de la cuenta de cobro (se usan en el servidor; el JS solo ayuda)."""
import re

# usuario@dominio.ext : sin espacios, una sola @, dominio con punto y extensión de 2+ letras
EMAIL_RE = re.compile(r'^[A-Za-z0-9._%+\-]+@[A-Za-z0-9](?:[A-Za-z0-9\-]*[A-Za-z0-9])?(?:\.[A-Za-z0-9](?:[A-Za-z0-9\-]*[A-Za-z0-9])?)*\.[A-Za-z]{2,}$')

_DV_PESOS = [3, 7, 13, 17, 19, 23, 29, 37, 41, 43, 47, 53, 59, 67, 71]


def nit_dv(nit):
    """Dígito de verificación de un NIT según el algoritmo de la DIAN."""
    digits = [int(c) for c in reversed(str(nit))]
    total = sum(d * _DV_PESOS[i] for i, d in enumerate(digits))
    resto = total % 11
    return resto if resto in (0, 1) else 11 - resto


def email_error(email):
    """Mensaje de error del correo, o None si es válido (vacío = válido, es opcional)."""
    if not email:
        return None
    if ' ' in email:
        return 'El correo no puede tener espacios.'
    if email.count('@') != 1:
        return 'El correo debe tener una sola @ (ej. nombre@empresa.com).'
    usuario, dominio = email.split('@')
    if not usuario:
        return 'Falta lo que va antes de la @ en el correo (ej. nombre@empresa.com).'
    if '.' not in dominio:
        return 'Al correo le falta el dominio completo después de la @ (ej. @gmail.com).'
    if len(email) > 150 or not EMAIL_RE.match(email):
        return 'El correo no es válido. Escríbelo completo, ej. nombre@empresa.com.'
    return None


def document_error(doc_type, number):
    if not number:
        return 'Escribe el número de documento.'
    if doc_type in ('NIT', 'CC'):
        if not number.isdigit():
            return f'El {"NIT" if doc_type == "NIT" else "número de cédula"} solo lleva números (sin puntos, guiones ni el DV).'
        if doc_type == 'NIT' and not 6 <= len(number) <= 15:
            return 'El NIT debe tener entre 6 y 15 dígitos (sin el dígito de verificación).'
        if doc_type == 'CC' and not 5 <= len(number) <= 10:
            return 'La cédula debe tener entre 5 y 10 dígitos.'
    elif not re.fullmatch(r'[A-Za-z0-9]{4,20}', number):
        return 'El documento solo lleva letras y números (entre 4 y 20).'
    return None


def phone_error(phone):
    if not phone:
        return None
    digits = re.sub(r'[\s\-()+]', '', phone)
    if not digits.isdigit() or not 7 <= len(digits) <= 12:
        return 'El teléfono debe tener entre 7 y 12 números.'
    return None

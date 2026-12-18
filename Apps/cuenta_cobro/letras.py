"""Valor en letras para documentos en pesos colombianos (ej. cuenta de cobro)."""
from decimal import ROUND_HALF_UP, Decimal

_UNIDADES = ['', 'UN', 'DOS', 'TRES', 'CUATRO', 'CINCO', 'SEIS', 'SIETE', 'OCHO', 'NUEVE',
             'DIEZ', 'ONCE', 'DOCE', 'TRECE', 'CATORCE', 'QUINCE', 'DIECISÉIS', 'DIECISIETE',
             'DIECIOCHO', 'DIECINUEVE', 'VEINTE', 'VEINTIÚN', 'VEINTIDÓS', 'VEINTITRÉS',
             'VEINTICUATRO', 'VEINTICINCO', 'VEINTISÉIS', 'VEINTISIETE', 'VEINTIOCHO', 'VEINTINUEVE']
_DECENAS = ['', '', '', 'TREINTA', 'CUARENTA', 'CINCUENTA', 'SESENTA', 'SETENTA', 'OCHENTA', 'NOVENTA']
_CENTENAS = ['', 'CIENTO', 'DOSCIENTOS', 'TRESCIENTOS', 'CUATROCIENTOS', 'QUINIENTOS',
             'SEISCIENTOS', 'SETECIENTOS', 'OCHOCIENTOS', 'NOVECIENTOS']


def _menor_mil(n):
    """0..999 en letras ('' para 0)."""
    if n == 0:
        return ''
    if n == 100:
        return 'CIEN'
    centenas, resto = divmod(n, 100)
    partes = [_CENTENAS[centenas]] if centenas else []
    if resto < 30:
        if resto:
            partes.append(_UNIDADES[resto])
    else:
        decenas, unidades = divmod(resto, 10)
        partes.append(_DECENAS[decenas] + (f' Y {_UNIDADES[unidades]}' if unidades else ''))
    return ' '.join(partes)


def numero_en_letras(n):
    """Entero no negativo en letras, en mayúsculas ('CERO' para 0)."""
    n = int(n)
    if n < 0:
        raise ValueError('Solo números positivos')
    if n == 0:
        return 'CERO'
    millones, resto = divmod(n, 1_000_000)
    miles, unidades = divmod(resto, 1000)
    partes = []
    if millones:
        partes.append('UN MILLÓN' if millones == 1 else f'{numero_en_letras(millones)} MILLONES')
    if miles:
        partes.append('MIL' if miles == 1 else f'{_menor_mil(miles)} MIL')
    if unidades:
        partes.append(_menor_mil(unidades))
    return ' '.join(partes)


def valor_en_letras(valor):
    """Ej.: 2500000 -> 'DOS MILLONES QUINIENTOS MIL PESOS M/CTE'.

    'De pesos' cuando el número termina en millones redondos (regla del español).
    Los centavos se escriben solo si existen.
    """
    valor = Decimal(valor or 0).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)
    pesos = int(valor)
    centavos = int((valor - pesos) * 100)
    texto = numero_en_letras(pesos)
    if pesos == 1:
        texto = 'UN PESO'
    elif pesos and pesos % 1_000_000 == 0:
        texto += ' DE PESOS'
    else:
        texto += ' PESOS'
    if centavos:
        texto += f' CON {numero_en_letras(centavos)} CENTAVOS'
    return texto + ' M/CTE'

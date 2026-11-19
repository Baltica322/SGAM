from io import BytesIO
from xml.sax.saxutils import escape

from django.utils import timezone
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import LongTable, Paragraph, SimpleDocTemplate, Spacer, TableStyle


def generar_pdf_cobranza(registros, filtros):
    salida = BytesIO()
    documento = SimpleDocTemplate(
        salida, pagesize=landscape(A4), leftMargin=36, rightMargin=36,
        topMargin=32, bottomMargin=32, title='SGAM - Reporte financiero',
    )
    estilos = getSampleStyleSheet()
    titulo = estilos['Heading1']
    titulo.textColor = colors.HexColor('#105447')
    texto = estilos['BodyText']

    def moneda(monto):
        numero = f'{monto:,.2f}'.replace(',', '_').replace('.', ',').replace('_', '.')
        return '$' + numero.removesuffix(',00')

    def fecha(valor):
        return timezone.localtime(valor).strftime('%d/%m/%Y') if valor else '—'

    filtros_visibles = [
        f'{etiqueta} {filtros[clave]}'
        for clave, etiqueta in (
            ('desde', 'Desde'), ('hasta', 'Hasta'), ('estado', 'Estado'), ('buscar', 'Búsqueda'),
        ) if filtros.get(clave)
    ]
    resumen = ' · '.join(
        f'{etiqueta} {moneda(sum(fila[campo] for fila in registros))}'
        for etiqueta, campo in [('Facturado', 'monto'), ('Recibido', 'recibido'), ('Saldo', 'saldo')]
    )
    contenido = [
        Paragraph('Reporte financiero de arriendos', titulo),
        Paragraph(escape(' · '.join(filtros_visibles) or 'Todos los arriendos'), texto),
        Paragraph(escape(f'{len(registros)} arriendo(s) · {resumen}'), texto),
        Spacer(1, 12),
    ]
    if registros:
        filas = [['Cliente', 'Maquinaria', 'Trabajo', 'Inicio', 'Vence', 'Monto', 'Recibido', 'Saldo', 'Estado']]
        for fila in registros:
            filas.append([
                Paragraph(escape(str(fila[campo]) + (f" ({fila['unidad']})" if campo == 'tipo' else '')), texto)
                for campo in ('cliente', 'maquinaria', 'tipo')
            ] + [
                fecha(fila['fecha_inicio']), fecha(fila['fecha_vencimiento']),
                moneda(fila['monto']), moneda(fila['recibido']), moneda(fila['saldo']), fila['estado'],
            ])
        tabla = LongTable(filas, colWidths=[125, 115, 108, 60, 60, 75, 75, 75, 74], repeatRows=1, hAlign='LEFT')
        tabla.setStyle(TableStyle([
            ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#105447')),
            ('TEXTCOLOR', (0, 0), (-1, 0), colors.white),
            ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
            ('FONTSIZE', (0, 0), (-1, -1), 9),
            ('ROWBACKGROUNDS', (0, 1), (-1, -1), [colors.white, colors.HexColor('#f0f5f2')]),
            ('VALIGN', (0, 0), (-1, -1), 'TOP'),
            ('ALIGN', (5, 1), (7, -1), 'RIGHT'),
            ('BOTTOMPADDING', (0, 0), (-1, -1), 7),
        ]))
        contenido.append(tabla)
    else:
        contenido.append(Paragraph('No hay arriendos para estos filtros.', texto))

    def pie(pagina, doc):
        pagina.setFillColor(colors.HexColor('#466258'))
        pagina.setFont('Helvetica', 9)
        pagina.drawString(36, 18, 'SGAM · Fundo San Carlos')
        pagina.drawRightString(doc.pagesize[0] - 36, 18, f'Página {doc.page}')

    documento.build(contenido, onFirstPage=pie, onLaterPages=pie)
    salida.seek(0)
    return salida
